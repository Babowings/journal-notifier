"""LLM-based relevance scoring for papers."""

from __future__ import annotations

import json
import logging
import re

import requests

from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_SECONDS
from .models import Paper

logger = logging.getLogger("journal_notifier")


def filter_papers_by_llm_relevance(
    papers: list[Paper],
    topic: str,
    threshold: float,
) -> list[Paper]:
    """Keep only papers whose LLM-assessed relevance >= *threshold*."""
    if not papers:
        return papers
    if not LLM_API_KEY:
        raise RuntimeError("LLM_API_KEY is empty")

    scores = _llm_relevance_scores(papers, topic)
    if len(scores) != len(papers):
        raise RuntimeError(
            f"invalid score count from LLM (expected={len(papers)}, got={len(scores)})"
        )

    effective_threshold = max(0.0, min(1.0, threshold))
    return [
        paper
        for paper, score in zip(papers, scores)
        if score >= effective_threshold
    ]


# ── Internal helpers ───────────────────────────────────────────────────────

def _llm_relevance_scores(papers: list[Paper], topic: str) -> list[float]:
    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "user", "content": _build_relevance_prompt(papers, topic)}],
    }
    try:
        response = requests.post(
            url=f"{LLM_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            data=json.dumps(payload),
            timeout=max(5, LLM_TIMEOUT_SECONDS),
        )
        response.raise_for_status()
        body = response.json()
    except requests.RequestException as exc:
        raise RuntimeError(f"LLM request error: {exc}") from exc
    except ValueError as exc:
        raise RuntimeError("LLM response is not valid JSON") from exc

    message = body.get("choices", [{}])[0].get("message", {})
    content = (message.get("content") or "").strip()
    if not content:
        raise RuntimeError("LLM returned empty relevance response")

    scores = _parse_relevance_scores(content)
    return [max(0.0, min(1.0, score)) for score in scores]


def _build_relevance_prompt(papers: list[Paper], topic: str) -> str:
    paper_lines: list[str] = []
    for idx, paper in enumerate(papers, start=1):
        abstract = (paper.abstract or "").replace("\n", " ").strip()
        if len(abstract) > 700:
            abstract = abstract[:700] + "..."
        paper_lines.append(
            f"{idx}. title: {paper.title}\n"
            f"   source: {paper.source}\n"
            f"   abstract: {abstract}"
        )

    joined = "\n".join(paper_lines)
    return (
        "Score each paper for semantic relevance to the target research topic. "
        "Return only JSON with this shape: {\"scores\": [0.0, 0.0, ...]}. "
        "The array length must equal the number of papers and keep the same order. "
        "Each score must be a float from 0.0 to 1.0. No markdown, no explanations.\n\n"
        f"Target topic: {topic}\n\n"
        f"Papers:\n{joined}"
    )


def _parse_relevance_scores(content: str) -> list[float]:
    raw = content.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

    parsed = _load_json_with_fallback(raw)
    if not isinstance(parsed, dict):
        raise RuntimeError("LLM relevance response is not a JSON object")

    scores = parsed.get("scores")
    if not isinstance(scores, list):
        raise RuntimeError("LLM relevance response missing 'scores' list")

    try:
        return [float(score) for score in scores]
    except (TypeError, ValueError) as exc:
        raise RuntimeError("LLM relevance scores must be numeric") from exc


def _load_json_with_fallback(raw: str) -> dict | list:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", raw)
        if not match:
            raise RuntimeError("LLM relevance response is not parseable JSON")
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise RuntimeError("LLM relevance response is not parseable JSON") from exc
