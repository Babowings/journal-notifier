"""QQ bot notifier using qq-botpy SDK.

Modeled after nanobot's QQ channel implementation.
Requires: pip install qq-botpy
Configure: QQ_APP_ID, QQ_APP_SECRET from q.qq.com
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import Iterable

from ..config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    LLM_TIMEOUT_SECONDS,
    QQ_APP_ID,
    QQ_APP_SECRET,
    QQ_TARGET_OPENID,
    QQ_TARGET_TYPE,
)
from ..models import Paper
from .base import BaseNotifier

logger = logging.getLogger("journal_notifier")

try:
    import botpy
    from botpy.message import C2CMessage

    QQ_AVAILABLE = True
except ImportError:
    QQ_AVAILABLE = False
    botpy = None
    C2CMessage = None

import requests

from functools import lru_cache

# ── keyword cache (same pattern as original feishu.py) ─────────────────────────────


def _parse_llm_concepts(raw: str, max_items: int) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []

    parsed: list[str] = []
    try:
        data = json.loads(text)
        if isinstance(data, list):
            parsed = [str(item).strip() for item in data]
    except Exception:
        lines = [segment.strip() for segment in re.split(r"\n|,", text) if segment.strip()]
        parsed = [re.sub(r"^[\-\*\d\.\)\s]+", "", line).strip() for line in lines]

    concepts: list[str] = []
    seen: set[str] = set()
    for item in parsed:
        cleaned = item.strip().strip("\"'").strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if len(cleaned) < 4:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        concepts.append(cleaned)
        if len(concepts) >= max_items:
            break
    return concepts


def _llm_concept_keywords(paper: Paper, max_items: int = 5) -> list[str]:
    if not LLM_API_KEY:
        return []

    prompt = (
        "Extract 3-5 concept-level research keywords from the paper title and abstract. "
        "Return only a JSON array of short concept phrases (2-5 words each). "
        "Use domain concepts, not isolated words, not author names, not venue names.\n\n"
        f"Title: {paper.title}\n"
        f"Abstract: {paper.abstract}"
    )
    payload = {
        "model": LLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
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
        message = body.get("choices", [{}])[0].get("message", {})
        content = (message.get("content") or "").strip()
        return _parse_llm_concepts(content, max_items)
    except Exception as exc:
        logger.warning("concept keyword generation failed: %s", exc)
        return []


def _summarize_keywords(paper: Paper, top_n: int = 5) -> str:
    return _summarize_keywords_cached(paper.title, paper.abstract, top_n)


@lru_cache(maxsize=256)
def _summarize_keywords_cached(title: str, abstract: str, top_n: int) -> str:
    dummy_paper = Paper(
        title=title, authors=[], abstract=abstract, summary="",
        url="", source="", published=datetime.now(timezone.utc),
    )
    concepts = _llm_concept_keywords(dummy_paper, max_items=top_n)
    return ", ".join(concepts) if concepts else "N/A"


# ── message formatting ──────────────────────────────────────────────────────

def format_papers(papers: Iterable[Paper]) -> str:
    paper_list = list(papers)
    lines = [f"今日论文更新: ({len(paper_list)})\n"]
    for idx, paper in enumerate(paper_list, start=1):
        authors = ", ".join(paper.authors[:5])
        if len(paper.authors) > 5:
            authors += ", et al."
        if idx > 1:
            lines.append("")
        lines.append(f"{idx}) {paper.title}")
        lines.append(f"Authors: {authors}")
        lines.append(f"Source: {paper.source} | Date: {paper.published.date()}")
        lines.append(f"Keywords: {_summarize_keywords(paper)}")
        lines.append(f"Summary: {paper.summary or paper.abstract}")
        lines.append(f"URL: {paper.url}")
    return "\n".join(lines)


def format_no_match_message() -> str:
    return "今日论文更新: (0)\n\n未找到匹配当前过滤规则的论文。"


# ── QQ notifier ─────────────────────────────────────────────────────────────

class QQNotifier(BaseNotifier):
    """Send notifications via QQ bot (qq-botpy SDK)."""

    name = "qq"

    def __init__(self):
        if not QQ_AVAILABLE:
            raise RuntimeError(
                "qq-botpy SDK not installed. Run: pip install qq-botpy"
            )
        if not QQ_APP_ID or not QQ_APP_SECRET:
            raise RuntimeError(
                "QQ_APP_ID and QQ_APP_SECRET are required. Get them from q.qq.com"
            )

    def notify(self, papers: Iterable[Paper]) -> None:
        content = format_papers(papers)
        self._send(content)

    def notify_no_match(self) -> None:
        self._send(format_no_match_message())

    def test(self) -> None:
        test_paper = Paper(
            title="测试论文 — Journal Notifier",
            authors=["journal-notifier"],
            abstract="这是一条测试消息，用于验证 QQ 推送是否正常工作。",
            summary="",
            url="https://example.com/test",
            source="journal-notifier",
            published=datetime.now(timezone.utc),
        )
        self._send(format_papers([test_paper]))
        logger.info("QQ test message sent")

    def _send(self, content: str) -> None:
        """Send message via qq-botpy SDK."""
        asyncio.run(self._async_send(content))

    async def _async_send(self, content: str) -> None:
        intents = botpy.Intents(public_messages=True)

        class _PushBot(botpy.Client):
            def __init__(self):
                super().__init__(intents=intents)

        client = _PushBot()

        async def _do_send():
            # Wait for the client to be ready
            if QQ_TARGET_TYPE == "group":
                await client.api.post_group_message(
                    group_openid=QQ_TARGET_OPENID,
                    msg_type=0,
                    content=content,
                )
            else:
                await client.api.post_c2c_message(
                    openid=QQ_TARGET_OPENID,
                    msg_type=0,
                    content=content,
                )
            logger.info("QQ message sent to %s:%s", QQ_TARGET_TYPE, QQ_TARGET_OPENID)

        # For push-only use, we start the client, send, then close
        try:
            await client.start(appid=QQ_APP_ID, secret=QQ_APP_SECRET)
            await _do_send()
        except Exception as e:
            logger.error("QQ send failed: %s", e)
        finally:
            await client.close()
