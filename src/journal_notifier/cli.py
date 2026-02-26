from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .config import (
    DAYS_BACK,
    KEYWORDS_FILE,
    LLM_RELEVANCE_SCORE_THRESHOLD,
    LLM_RELEVANCE_TOPIC,
    LOG_FILE,
    NOTIFY_EMAIL,
    NOTIFY_QQ,
    load_rss_feeds,
)
from .dedup import deduplicate_papers, filter_previously_sent_papers, load_logged_paper_urls
from .keywords import filter_papers_by_keywords, load_keyword_rules
from .models import Paper
from .relevance import filter_papers_by_llm_relevance
from .scheduler import schedule_daily
from .sources.rss import fetch_rss
from .summarize import summarize_papers
from .utils import utc_now

logger = logging.getLogger("journal_notifier")


# ── Notifier helpers ────────────────────────────────────────────────────────

def _get_notifiers():
    """Build list of active notifiers based on config flags."""
    notifiers = []
    if NOTIFY_QQ:
        from .notifiers.qq_bot import QQNotifier
        notifiers.append(QQNotifier())
    if NOTIFY_EMAIL:
        from .notifiers.email_notifier import EmailNotifier
        notifiers.append(EmailNotifier())
    return notifiers


def _notify_all(notifiers, papers):
    """Send papers to all active notifiers."""
    for n in notifiers:
        try:
            n.notify(papers)
        except Exception as exc:
            logger.error("%s notification failed: %s", n.name, exc)


def _notify_no_match_all(notifiers):
    """Send no-match message to all active notifiers."""
    for n in notifiers:
        try:
            n.notify_no_match()
        except Exception as exc:
            logger.error("%s no-match notification failed: %s", n.name, exc)


# ── Fetch ──────────────────────────────────────────────────────────────────

def fetch_all_papers() -> list[Paper]:
    """Fetch papers from all subscribed journal RSS feeds."""
    rss_feeds = load_rss_feeds()
    if not rss_feeds:
        logger.warning("no RSS feeds configured in journals.json")
        return []
    logger.info("fetching from %d RSS feeds", len(rss_feeds))
    return fetch_rss(rss_feeds, DAYS_BACK)


# ── Filters ────────────────────────────────────────────────────────────────

def apply_runtime_filters(papers: list[Paper], include_sent_papers: bool) -> list[Paper]:
    """Apply keyword, log-based, and AI relevance filters in sequence."""
    keyword_rules = load_keyword_rules(KEYWORDS_FILE)
    if keyword_rules.has_rules():
        before_keywords = len(papers)
        papers = filter_papers_by_keywords(papers, keyword_rules)
        logger.info("papers after keywords filter (%s, %d keywords): %d / %d",
                     KEYWORDS_FILE, keyword_rules.keyword_count, len(papers), before_keywords)

    if include_sent_papers:
        logger.info("sent-paper filter bypassed via --include-sent-papers")
    else:
        logged_urls = load_logged_paper_urls(LOG_FILE)
        if logged_urls:
            before_log_filter = len(papers)
            papers = filter_previously_sent_papers(papers, logged_urls)
            logger.info("papers after sent-paper log filter (%s): %d / %d",
                         LOG_FILE, len(papers), before_log_filter)

    # AI relevance filter — keep only papers related to user's research direction
    if LLM_RELEVANCE_TOPIC:
        before_relevance_filter = len(papers)
        try:
            papers = filter_papers_by_llm_relevance(
                papers,
                LLM_RELEVANCE_TOPIC,
                LLM_RELEVANCE_SCORE_THRESHOLD,
            )
            logger.info("papers after AI relevance filter (topic=%s, threshold=%.2f): %d / %d",
                         LLM_RELEVANCE_TOPIC, LLM_RELEVANCE_SCORE_THRESHOLD,
                         len(papers), before_relevance_filter)
        except RuntimeError as exc:
            logger.warning("AI relevance filter failed, keeping all papers: %s", exc)
    else:
        logger.info("no research direction set (LLM_RELEVANCE_TOPIC), skipping AI filter")

    return papers


# ── Log ───────────────────────────────────────────────────────────────────

def write_log(papers: list[Paper]) -> None:
    """Append matched papers to the log file."""
    if not LOG_FILE:
        return

    path = Path(LOG_FILE)
    if path.parent:
        path.parent.mkdir(parents=True, exist_ok=True)

    timestamp = utc_now().isoformat()
    lines = [f"{timestamp} matched_papers={len(papers)}"]
    for paper in papers:
        authors = ", ".join(paper.authors[:5])
        if len(paper.authors) > 5:
            authors += ", et al."
        lines.append(
            f"- {paper.title} | {authors} | {paper.source} | {paper.published.date()} | {paper.url}"
        )

    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


# ── Run ───────────────────────────────────────────────────────────────────

def run_once(include_sent_papers: bool = False) -> None:
    """Execute the full pipeline: fetch → filter → summarize → notify."""
    logger.info("run started at %s", utc_now().isoformat())

    notifiers = _get_notifiers()
    if not notifiers:
        raise SystemExit(
            "No notification channel enabled. Set NOTIFY_QQ=true and/or NOTIFY_EMAIL=true in .env"
        )

    papers = fetch_all_papers()

    fetched_count = len(papers)
    papers = deduplicate_papers(papers)
    if len(papers) != fetched_count:
        logger.info("papers after same-run dedup: %d / %d", len(papers), fetched_count)

    logger.info("fetched papers before filters: %d", len(papers))

    papers = apply_runtime_filters(papers, include_sent_papers)

    if not papers:
        logger.info("no papers matched; sending no-match notification")
        _notify_no_match_all(notifiers)
        return

    papers = summarize_papers(papers)
    write_log(papers)
    logger.info("sending %d papers to %d channel(s)", len(papers), len(notifiers))
    _notify_all(notifiers, papers)
    logger.info("notifications sent")


def run_test(channel: str) -> None:
    """Send a test message via the specified channel."""
    if channel == "email":
        from .notifiers.email_notifier import EmailNotifier
        EmailNotifier().test()
    elif channel == "qq":
        from .notifiers.qq_bot import QQNotifier
        QQNotifier().test()
    else:
        raise SystemExit(f"Unknown test channel: {channel}. Use --test-email or --test-qq")


# ── CLI ───────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Journal Notifier — paper update alerts via QQ bot and email",
    )
    parser.add_argument("--once", action="store_true", help="run once and exit")
    parser.add_argument("--schedule", action="store_true", help="run daily on schedule")
    parser.add_argument("--test-email", action="store_true", help="send a test email and exit")
    parser.add_argument("--test-qq", action="store_true", help="send a test QQ message and exit")
    parser.add_argument(
        "--include-sent-papers",
        action="store_true",
        help="bypass matched_papers.log dedup filter and include papers sent before",
    )
    args = parser.parse_args()

    if args.test_email:
        run_test("email")
    elif args.test_qq:
        run_test("qq")
    elif args.schedule:
        schedule_daily(lambda: run_once(include_sent_papers=args.include_sent_papers))
    else:
        run_once(include_sent_papers=args.include_sent_papers)


if __name__ == "__main__":
    main()
