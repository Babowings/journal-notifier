from __future__ import annotations

import html
import json
import logging
import re
import time

import requests

from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_SECONDS
from .models import Paper

logger = logging.getLogger("journal_notifier")


_LEADING_CLEANUP_PATTERNS: tuple[tuple[str, int], ...] = (
    (r"^\s*arxiv\s*:\s*\S+\s*(announce\s*type\s*:\s*[^:]+)?\s*", re.IGNORECASE),
    (r"^\s*summary\s*:\s*", re.IGNORECASE),
    (r"^\s*abstract\s*:\s*", re.IGNORECASE),
    (r"^\s*[^.]{0,120}?\bpublished\s+online\b[^.]*[.;:]\s*", re.IGNORECASE),
    (r"^\s*doi\s*[:\s]\s*10\.\S+\s*", re.IGNORECASE),
    (r"^\s*[^.]{0,140}?\bdoi\s*[:\s]\s*10\.\S+\s*", re.IGNORECASE),
    (r"^\s*(?:doi\s*[:\s]*)?(?:10\.)?\\d{3,9}/\S+\s*", re.IGNORECASE),
    (r"^\s*[,;:\-]+\s*", 0),
)


def _collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


def _strip_leading_noise(text: str) -> str:
    cleaned = text
    for pattern, flags in _LEADING_CLEANUP_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=flags)
    return cleaned


def extract_abstract(text: str, limit: int = 380) -> str:
    cleaned = html.unescape(text or "")
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = _collapse_whitespace(cleaned)

    if re.search(r"\babstract\s*:", cleaned, flags=re.IGNORECASE):
        parts = re.split(r"\babstract\s*:\s*", cleaned, flags=re.IGNORECASE)
        if len(parts) > 1 and len(parts[0]) < 160:
            cleaned = parts[-1].strip()

    cleaned = _strip_leading_noise(cleaned)
    cleaned = _collapse_whitespace(cleaned)

    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _heuristic_impact_sentence(title: str, venue: str) -> str:
    return "影响：若研究结论得到验证，该工作可能为后续相关研究和实际应用提供重要基础。"


def _fetch_url_context(url: str, timeout: int = 10) -> str:
    if not url:
        return ""
    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "journal-notifier/1.0"},
            allow_redirects=True,
        )
        response.raise_for_status()
    except Exception:
        return ""

    content_type = (response.headers.get("Content-Type") or "").lower()
    body = response.text if "text" in content_type or "html" in content_type else ""
    if not body:
        return ""

    body = re.sub(r"<script[^>]*>.*?</script>", " ", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<style[^>]*>.*?</style>", " ", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html.unescape(body)
    body = _collapse_whitespace(body)
    if len(body) > 2200:
        return body[:2200]
    return body


def _normalize_summary_text(text: str) -> str:
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"\*+", "", cleaned)
    cleaned = re.sub(r"^\s*summary\s*:\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    lines = [line.strip() for line in cleaned.split("\n") if line.strip()]
    return "\n".join(lines).strip()


def _ensure_impact_sentence(summary: str, title: str, venue: str) -> str:
    compact = _collapse_whitespace(summary)
    if not compact:
        return _heuristic_impact_sentence(title, venue)

    # If the summary already mentions impact (in Chinese or English), use as-is
    if "影响" in compact or "impact" in compact.lower():
        return compact

    # Append fallback impact sentence
    return f"{compact} {_heuristic_impact_sentence(title, venue)}"


def summarize_with_llm(paper: Paper, url_context: str) -> str:
    if not LLM_API_KEY:
        return ""

    author_text = ", ".join(paper.authors[:8]) if paper.authors else "Unknown authors"
    context_block = f"\nURL content excerpt: {url_context}\n" if url_context else "\nURL content excerpt: (not accessible)\n"
    prompt = (
        "你是一个学术论文摘要助手。请根据以下论文的标题、摘要和网页内容，用中文撰写一段简洁的总结（50-100字）。"
        "总结末尾必须包含一句以「影响：」开头的句子，说明该研究的潜在影响。"
        "不要使用 Markdown 格式。无论论文原文是什么语言，都必须用中文回复。\n\n"
        f"Title: {paper.title}\n"
        f"Authors: {author_text}\n"
        f"Venue: {paper.source}\n"
        f"Abstract: {paper.abstract}\n"
        f"URL: {paper.url}"
        f"{context_block}"
    )

    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
    }

    max_retries = 5
    backoff = 5  # seconds

    for attempt in range(max_retries + 1):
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
            # Retry on 429 (rate limit) or 5xx (server error)
            if response.status_code == 429 or response.status_code >= 500:
                wait = backoff * (2 ** attempt)
                logger.warning("LLM returned %d, retrying in %ds (attempt %d/%d)",
                               response.status_code, wait, attempt + 1, max_retries)
                time.sleep(wait)
                continue

            response.raise_for_status()
            body = response.json()
            message = body.get("choices", [{}])[0].get("message", {})
            content = (message.get("content") or "").strip()
            return _normalize_summary_text(content)

        except requests.exceptions.Timeout:
            wait = backoff * (2 ** attempt)
            logger.warning("LLM request timed out, retrying in %ds (attempt %d/%d)",
                           wait, attempt + 1, max_retries)
            time.sleep(wait)
            continue

        except Exception as exc:
            logger.warning("LLM summary generation failed: %s", exc)
            return ""

    logger.warning("LLM summary generation failed after %d retries", max_retries)
    return ""


def _fallback_summary(paper: Paper) -> str:
    abstract = _collapse_whitespace(paper.abstract)
    if not abstract:
        abstract = "No abstract is available in metadata."
    return _ensure_impact_sentence(abstract, paper.title, paper.source)


def summarize_papers(papers: list[Paper]) -> list[Paper]:
    for paper in papers:
        paper.abstract = extract_abstract(paper.abstract)
        url_context = _fetch_url_context(paper.url)
        generated_summary = summarize_with_llm(paper, url_context)
        paper.summary = _ensure_impact_sentence(generated_summary, paper.title, paper.source)
        if not paper.summary:
            paper.summary = _fallback_summary(paper)
    return papers
