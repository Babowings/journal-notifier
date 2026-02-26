"""Paper deduplication and log-based filtering."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from .models import Paper


# ── Log-based filtering (skip previously sent papers) ──────────────────────

def load_logged_paper_urls(log_file: str) -> set[str]:
    """Parse logged paper URLs from the matched-papers log file."""
    if not log_file:
        return set()

    path = Path(log_file)
    if not path.exists():
        return set()

    urls: set[str] = set()
    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line.startswith("- "):
                continue
            parts = line.split(" | ")
            if len(parts) < 5:
                continue
            url = parts[-1].strip()
            if url:
                urls.add(url)
    return urls


def filter_previously_sent_papers(papers: list[Paper], logged_urls: set[str]) -> list[Paper]:
    """Remove papers whose URL was already logged."""
    if not logged_urls:
        return papers
    return [paper for paper in papers if paper.url not in logged_urls]


# ── Same-run deduplication ─────────────────────────────────────────────────

def deduplicate_papers(papers: list[Paper]) -> list[Paper]:
    """Remove duplicate papers by URL, DOI, or normalized title."""
    seen: set[str] = set()
    deduped: list[Paper] = []

    for paper in papers:
        keys = _paper_dedup_keys(paper)
        if any(key in seen for key in keys):
            continue

        deduped.append(paper)
        seen.update(keys)

    return deduped


# ── Internal helpers ───────────────────────────────────────────────────────

def _paper_dedup_keys(paper: Paper) -> list[str]:
    keys: list[str] = []

    normalized_url = _normalize_url(paper.url)
    if normalized_url:
        keys.append(f"url:{normalized_url}")
        doi = _extract_doi(normalized_url)
        if doi:
            keys.append(f"doi:{doi}")

    title_key = _normalize_title(paper.title)
    if title_key:
        keys.append(f"title:{title_key}")

    return keys


def _normalize_url(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""

    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return urlunparse((scheme, netloc, path, parsed.params, parsed.query, ""))


def _extract_doi(value: str) -> str:
    match = re.search(r"10\.\d{4,9}/[^\s?#]+", value, flags=re.IGNORECASE)
    if not match:
        return ""
    return match.group(0).rstrip(".,;:)\"").lower()


def _normalize_title(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", (value or "").strip().lower())
    cleaned = re.sub(r"[^\w ]+", "", cleaned)
    return cleaned
