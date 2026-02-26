"""Centralized logging for Journal Notifier."""

from __future__ import annotations

import logging
import os
from pathlib import Path

LOG_DIR = Path(os.getenv("LOG_DIR", "logs"))
LOG_DIR.mkdir(parents=True, exist_ok=True)

_LOG_FILE = LOG_DIR / "journal_notifier.log"

# ── Formatter ──────────────────────────────────────────────────────────────

_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_formatter = logging.Formatter(_FORMAT, datefmt=_DATE_FORMAT)

# ── Logger ─────────────────────────────────────────────────────────────────

logger = logging.getLogger("journal_notifier")
logger.setLevel(logging.DEBUG)

# File handler — all logs persist to disk
_file_handler = logging.FileHandler(str(_LOG_FILE), encoding="utf-8")
_file_handler.setLevel(logging.DEBUG)
_file_handler.setFormatter(_formatter)
logger.addHandler(_file_handler)

# Console handler — also show in terminal
_console_handler = logging.StreamHandler()
_console_handler.setLevel(logging.INFO)
_console_handler.setFormatter(_formatter)
logger.addHandler(_console_handler)
