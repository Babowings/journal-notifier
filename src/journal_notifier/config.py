from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from .utils import parse_bool, parse_float, parse_int

load_dotenv()

# ── Search ──────────────────────────────────────────────────────────────────
DAYS_BACK = parse_int(os.getenv("DAYS_BACK"), 1)
KEYWORDS_FILE = os.getenv("KEYWORDS_FILE", "data/keywords.json").strip()
LOG_FILE = os.getenv("LOG_FILE", "logs/matched_papers.log").strip()

# ── LLM (OpenAI-compatible API) ────────────────────────────────────────────
LLM_API_KEY = os.getenv("LLM_API_KEY", os.getenv("OPENROUTER_API_KEY", "")).strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").strip().rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL", os.getenv("OPENROUTER_MODEL", "")).strip()
LLM_TIMEOUT_SECONDS = parse_int(os.getenv("LLM_TIMEOUT_SECONDS", os.getenv("OPENROUTER_TIMEOUT_SECONDS")), 60)
LLM_RELEVANCE_TOPIC = os.getenv("LLM_RELEVANCE_TOPIC", "").strip()
LLM_RELEVANCE_SCORE_THRESHOLD = parse_float(
    os.getenv("LLM_RELEVANCE_SCORE_THRESHOLD"),
    0.7,
)

# ── Journals (RSS feeds from JSON file) ─────────────────────────────────────
JOURNALS_FILE = os.getenv("JOURNALS_FILE", "data/journals.json").strip()


def load_rss_feeds() -> list[str]:
    """Load RSS feed URLs from journals.json."""
    path = Path(JOURNALS_FILE)
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as f:
            journals = json.load(f)
        return [
            j["rss_url"].strip()
            for j in journals
            if isinstance(j, dict) and j.get("rss_url", "").strip()
        ]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        logging.getLogger("journal_notifier").warning("failed to load %s: %s", JOURNALS_FILE, exc)
        return []


# ── Scheduling ──────────────────────────────────────────────────────────────
TIMEZONE = os.getenv("TIMEZONE", "Asia/Shanghai").strip()
RUN_TIME = os.getenv("RUN_TIME", "09:00").strip()
SCHEDULER_MISFIRE_GRACE_SECONDS = parse_int(
    os.getenv("SCHEDULER_MISFIRE_GRACE_SECONDS"), 60
)

# ── Notification channels ──────────────────────────────────────────────────
NOTIFY_QQ = parse_bool(os.getenv("NOTIFY_QQ"), False)
NOTIFY_EMAIL = parse_bool(os.getenv("NOTIFY_EMAIL"), False)

# ── QQ Bot (qq-botpy) ──────────────────────────────────────────────────────
QQ_APP_ID = os.getenv("QQ_APP_ID", "").strip()
QQ_APP_SECRET = os.getenv("QQ_APP_SECRET", "").strip()
QQ_TARGET_OPENID = os.getenv("QQ_TARGET_OPENID", "").strip()
QQ_TARGET_TYPE = os.getenv("QQ_TARGET_TYPE", "private").strip().lower()

# ── Email (SMTP) ──────────────────────────────────────────────────────────
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.qq.com").strip()
SMTP_PORT = parse_int(os.getenv("SMTP_PORT"), 465)
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_USE_SSL = parse_bool(os.getenv("SMTP_USE_SSL"), True)
EMAIL_FROM = os.getenv("EMAIL_FROM", "").strip()
EMAIL_TO = os.getenv("EMAIL_TO", "").strip()

