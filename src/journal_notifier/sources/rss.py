from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Iterable

import feedparser

from ..models import Paper
from ..utils import days_ago, utc_now

logger = logging.getLogger("journal_notifier")


def fetch_rss(feeds: Iterable[str], days_back: int) -> list[Paper]:
    feed_list = [feed for feed in feeds if feed]
    if not feed_list:
        return []

    cutoff = days_ago(days_back)
    papers: list[Paper] = []

    for feed_url in feed_list:
        try:
            feed = feedparser.parse(feed_url)
        except Exception as exc:
            logger.warning("failed to parse RSS feed %s: %s", feed_url, exc)
            continue
        source_name = feed.feed.get("title", "RSS")
        entry_count = len(feed.entries)
        matched = 0
        for entry in feed.entries:
            published = _entry_published(entry) or utc_now()
            if published < cutoff:
                continue

            title = (entry.get("title") or "").strip()
            summary = entry.get("summary") or entry.get("description") or ""
            url = entry.get("link") or ""
            authors = _entry_authors(entry)

            papers.append(
                Paper(
                    title=title,
                    authors=authors or ["Unknown"],
                    abstract=summary,
                    summary="",
                    url=url,
                    source=source_name,
                    published=published,
                )
            )
            matched += 1
        logger.info("RSS [%s] %d entries, %d within %d days", source_name, entry_count, matched, days_back)

    return papers


def _entry_published(entry: dict[str, object]) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            return datetime(*value[:6], tzinfo=timezone.utc)
    return None


def _entry_authors(entry: dict[str, object]) -> list[str]:
    authors = []
    for author in entry.get("authors", []):
        name = author.get("name", "").strip()
        if name:
            authors.append(name)

    if not authors:
        author = (entry.get("author") or "").strip()
        if author:
            authors.append(author)

    return authors
