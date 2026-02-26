"""FastAPI server for Journal Notifier management UI."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

logger = logging.getLogger("journal_notifier")

# ── Paths ──────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent.parent  # project root
DATA_DIR = BASE_DIR / "data"
JOURNALS_FILE = DATA_DIR / "journals.json"
KEYWORDS_FILE = DATA_DIR / "keywords.json"
ENV_FILE = BASE_DIR / ".env"
LOG_FILE = BASE_DIR / "logs" / "matched_papers.log"
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Journal Notifier", version="0.1.0")

# Serve static files
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ── Helpers ────────────────────────────────────────────────────────────────

def _read_json(path: Path) -> Any:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _read_env() -> dict[str, str]:
    """Parse .env file into a dict."""
    result: dict[str, str] = {}
    if not ENV_FILE.exists():
        return result
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        result[key.strip()] = value.strip()
    return result


def _write_env(settings: dict[str, str]) -> None:
    """Write settings back to .env, preserving comments and structure."""
    lines: list[str] = []
    existing_keys: set[str] = set()

    if ENV_FILE.exists():
        for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.partition("=")[0].strip()
                if key in settings:
                    lines.append(f"{key}={settings[key]}")
                    existing_keys.add(key)
                else:
                    lines.append(raw_line)
            else:
                lines.append(raw_line)

    # Append any new keys not already in the file
    for key, value in settings.items():
        if key not in existing_keys:
            lines.append(f"{key}={value}")

    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ── Models ─────────────────────────────────────────────────────────────────

class JournalIn(BaseModel):
    name: str
    rss_url: str = ""


class KeywordIn(BaseModel):
    section: str  # author / title / abstract
    pattern: str


class SettingsIn(BaseModel):
    settings: dict[str, str]


# ── Run state ──────────────────────────────────────────────────────────────

_run_lock = threading.Lock()
_run_status: dict[str, Any] = {"running": False, "last_result": None}


# ── SPA index ──────────────────────────────────────────────────────────────

@app.get("/")
async def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


# ── Journal CRUD ───────────────────────────────────────────────────────────

@app.get("/api/journals")
async def get_journals():
    return _read_json(JOURNALS_FILE)


@app.post("/api/journals")
async def add_journal(journal: JournalIn):
    journals = _read_json(JOURNALS_FILE)
    if not isinstance(journals, list):
        journals = []

    name_normalized = journal.name.strip().lower()
    rss_normalized = journal.rss_url.strip().rstrip("/").lower()

    for j in journals:
        if not isinstance(j, dict):
            continue
        # Dedup by name
        if j.get("name", "").strip().lower() == name_normalized:
            raise HTTPException(400, detail=f"期刊 '{journal.name}' 已存在")
        # Dedup by RSS URL
        if rss_normalized and j.get("rss_url", "").strip().rstrip("/").lower() == rss_normalized:
            raise HTTPException(400, detail=f"该 RSS 链接已被期刊 '{j.get('name', '?')}' 使用")

    journals.append({"name": journal.name.strip(), "rss_url": journal.rss_url.strip()})
    _write_json(JOURNALS_FILE, journals)
    return {"ok": True, "count": len(journals)}


@app.delete("/api/journals/{name}")
async def delete_journal(name: str):
    journals = _read_json(JOURNALS_FILE)
    if not isinstance(journals, list):
        raise HTTPException(404, detail="期刊未找到")

    normalized = name.strip().lower()
    new_list = [j for j in journals if not (isinstance(j, dict) and j.get("name", "").strip().lower() == normalized)]
    if len(new_list) == len(journals):
        raise HTTPException(404, detail=f"期刊 '{name}' 未找到")

    _write_json(JOURNALS_FILE, new_list)
    return {"ok": True, "count": len(new_list)}


# ── Keyword CRUD ───────────────────────────────────────────────────────────

@app.get("/api/keywords")
async def get_keywords():
    data = _read_json(KEYWORDS_FILE)
    if not isinstance(data, dict):
        data = {"author": [], "title": [], "abstract": []}
    return data


@app.post("/api/keywords")
async def add_keyword(kw: KeywordIn):
    section = kw.section.lower()
    if section not in ("author", "title", "abstract"):
        raise HTTPException(400, detail="section 必须为 author / title / abstract")

    data = _read_json(KEYWORDS_FILE)
    if not isinstance(data, dict):
        data = {"author": [], "title": [], "abstract": []}

    pattern = kw.pattern.strip()
    if not pattern:
        raise HTTPException(400, detail="关键词不能为空")

    if pattern in data.get(section, []):
        raise HTTPException(400, detail=f"关键词 '{pattern}' 已存在于 {section}")

    data.setdefault(section, []).append(pattern)
    _write_json(KEYWORDS_FILE, data)
    return {"ok": True}


@app.delete("/api/keywords/{section}/{pattern:path}")
async def delete_keyword(section: str, pattern: str):
    section = section.lower()
    if section not in ("author", "title", "abstract"):
        raise HTTPException(400, detail="section 必须为 author / title / abstract")

    data = _read_json(KEYWORDS_FILE)
    if not isinstance(data, dict):
        raise HTTPException(404, detail="关键词未找到")

    items = data.get(section, [])
    if pattern not in items:
        raise HTTPException(404, detail=f"关键词 '{pattern}' 未找到")

    items.remove(pattern)
    _write_json(KEYWORDS_FILE, data)
    return {"ok": True}


# ── Settings ───────────────────────────────────────────────────────────────

# Only user-facing keys exposed to the frontend
# Sensitive keys (API keys, SMTP password, QQ secret) stay in .env only
_FRONTEND_KEYS = [
    "DAYS_BACK",
    "LLM_RELEVANCE_TOPIC", "LLM_RELEVANCE_SCORE_THRESHOLD",
    "NOTIFY_QQ", "NOTIFY_EMAIL",
    "EMAIL_TO",
    "TIMEZONE", "RUN_TIME",
]


@app.get("/api/settings")
async def get_settings():
    env = _read_env()
    return {key: env.get(key, "") for key in _FRONTEND_KEYS}


@app.put("/api/settings")
async def update_settings(body: SettingsIn):
    current_env = _read_env()
    updates = {}
    for key, value in body.settings.items():
        if key not in _FRONTEND_KEYS:
            continue
        updates[key] = value

    current_env.update(updates)
    _write_env(current_env)
    return {"ok": True}


# ── Run control ────────────────────────────────────────────────────────────

@app.post("/api/run")
async def trigger_run():
    if _run_status["running"]:
        raise HTTPException(409, detail="上一次运行尚未结束")

    with _run_lock:
        t = threading.Thread(target=_background_run, daemon=True)
        t.start()

    return {"ok": True, "message": "运行已触发"}


@app.get("/api/status")
async def get_status():
    # Read tail of log file
    log_tail = ""
    if LOG_FILE.exists():
        content = LOG_FILE.read_text(encoding="utf-8", errors="replace")
        lines = content.strip().splitlines()
        log_tail = "\n".join(lines[-30:])

    # Next scheduled run
    next_run_str = ""
    if _scheduler_info.get("next_run"):
        next_run_str = _scheduler_info["next_run"]

    return {
        "running": _run_status["running"],
        "last_result": _run_status["last_result"],
        "log_tail": log_tail,
        "next_run": next_run_str,
        "schedule_enabled": _scheduler_info.get("enabled", False),
    }


# ── Scheduler ──────────────────────────────────────────────────────────────

_scheduler_info: dict[str, Any] = {"enabled": False, "next_run": ""}


def _start_scheduler():
    """Start a background APScheduler cron job for daily paper checking."""
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    from .config import RUN_TIME, TIMEZONE, SCHEDULER_MISFIRE_GRACE_SECONDS
    from .utils import parse_time_hhmm

    hour, minute = parse_time_hhmm(RUN_TIME)

    def _scheduled_job():
        """Run the notifier as a background subprocess."""
        if _run_status["running"]:
            logger.info("scheduled run skipped — previous run still active")
            return
        _background_run()

    def _update_next_run():
        try:
            jobs = scheduler.get_jobs()
            if jobs and jobs[0].next_run_time:
                _scheduler_info["next_run"] = jobs[0].next_run_time.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

    scheduler = BackgroundScheduler(timezone=TIMEZONE)
    trigger = CronTrigger(hour=hour, minute=minute)
    scheduler.add_job(
        _scheduled_job,
        trigger=trigger,
        name="daily-journal-notifier",
        misfire_grace_time=SCHEDULER_MISFIRE_GRACE_SECONDS,
    )
    scheduler.start()
    _scheduler_info["enabled"] = True
    _update_next_run()

    logger.info("daily schedule enabled: %02d:%02d (%s), next run: %s",
                hour, minute, TIMEZONE, _scheduler_info.get('next_run', '?'))


def _background_run():
    """Run the CLI pipeline in a subprocess, updating shared run status."""
    _run_status["running"] = True
    _run_status["last_result"] = None
    try:
        result = subprocess.run(
            [sys.executable, "-m", "journal_notifier", "--once"],
            capture_output=True,
            text=True,
            cwd=str(BASE_DIR),
            timeout=300,
        )
        _run_status["last_result"] = {
            "returncode": result.returncode,
            "stdout": result.stdout[-2000:] if result.stdout else "",
            "stderr": result.stderr[-1000:] if result.stderr else "",
        }
    except Exception as exc:
        _run_status["last_result"] = {
            "returncode": -1,
            "stdout": "",
            "stderr": str(exc),
        }
    finally:
        _run_status["running"] = False


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Journal Notifier Web UI")
    parser.add_argument(
        "--schedule", action="store_true",
        help="enable daily scheduled auto-run (in addition to Web UI)",
    )
    parser.add_argument(
        "--port", type=int, default=420,
        help="port to listen on (default: 420)",
    )
    args = parser.parse_args()

    if args.schedule:
        _start_scheduler()
    else:
        logger.info("schedule disabled (use --schedule to enable daily auto-run)")

    logger.info("starting web UI at http://localhost:%d", args.port)
    uvicorn.run(app, host="0.0.0.0", port=args.port)


if __name__ == "__main__":
    main()
