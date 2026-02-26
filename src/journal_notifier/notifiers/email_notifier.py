"""Email notifier using SMTP."""

from __future__ import annotations

import logging

import smtplib
import ssl
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Iterable

from ..config import (
    EMAIL_FROM,
    EMAIL_TO,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USE_SSL,
    SMTP_USER,
)
from ..models import Paper
from .base import BaseNotifier

logger = logging.getLogger("journal_notifier")


def _build_html(papers: list[Paper]) -> str:
    """Build an HTML email body for the paper list."""
    rows = []
    for idx, paper in enumerate(papers, start=1):
        authors = ", ".join(paper.authors[:5])
        if len(paper.authors) > 5:
            authors += ", et al."
        summary_text = paper.summary or paper.abstract or "N/A"
        rows.append(f"""
        <tr style="border-bottom:1px solid #eee;">
            <td style="padding:12px;vertical-align:top;color:#666;">{idx}</td>
            <td style="padding:12px;">
                <div style="font-weight:600;font-size:15px;margin-bottom:4px;">
                    <a href="{paper.url}" style="color:#1a73e8;text-decoration:none;">{paper.title}</a>
                </div>
                <div style="color:#555;font-size:13px;margin-bottom:4px;">{authors}</div>
                <div style="color:#888;font-size:12px;margin-bottom:6px;">
                    {paper.source} &middot; {paper.published.date()}
                </div>
                <div style="color:#333;font-size:13px;line-height:1.5;">{summary_text}</div>
            </td>
        </tr>""")

    rows_html = "\n".join(rows)
    return f"""
    <html>
    <body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;margin:0;padding:20px;background:#f5f5f5;">
        <div style="max-width:700px;margin:0 auto;background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.1);">
            <div style="background:linear-gradient(135deg,#1a73e8,#4285f4);padding:24px 28px;">
                <h1 style="color:#fff;margin:0;font-size:20px;">📄 论文更新通知</h1>
                <p style="color:rgba(255,255,255,0.85);margin:6px 0 0;font-size:14px;">共 {len(papers)} 篇匹配论文</p>
            </div>
            <table style="width:100%;border-collapse:collapse;">
                {rows_html}
            </table>
            <div style="padding:16px 28px;color:#999;font-size:12px;text-align:center;">
                由 Journal Notifier 自动发送
            </div>
        </div>
    </body>
    </html>
    """


def _build_no_match_html() -> str:
    return """
    <html>
    <body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;margin:0;padding:20px;background:#f5f5f5;">
        <div style="max-width:700px;margin:0 auto;background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.1);">
            <div style="background:linear-gradient(135deg,#1a73e8,#4285f4);padding:24px 28px;">
                <h1 style="color:#fff;margin:0;font-size:20px;">📄 论文更新通知</h1>
            </div>
            <div style="padding:32px 28px;text-align:center;color:#666;">
                <p style="font-size:16px;">今日未找到匹配的论文</p>
                <p style="font-size:13px;color:#999;">请检查关键词过滤规则或稍后重试</p>
            </div>
        </div>
    </body>
    </html>
    """


def _send_email(subject: str, html_body: str) -> None:
    """Send an HTML email via SMTP."""
    if not SMTP_HOST or not SMTP_USER:
        raise RuntimeError("SMTP_HOST and SMTP_USER are required for email notifications")

    recipients = [addr.strip() for addr in EMAIL_TO.split(",") if addr.strip()]
    if not recipients:
        raise RuntimeError("EMAIL_TO is required (comma-separated email addresses)")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = EMAIL_FROM or SMTP_USER
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if SMTP_USE_SSL:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context) as server:
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], recipients, msg.as_string())
    else:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], recipients, msg.as_string())

    logger.info("email sent to %s", recipients)


class EmailNotifier(BaseNotifier):
    """Send notifications via email (SMTP)."""

    name = "email"

    def __init__(self):
        if not SMTP_HOST or not SMTP_USER:
            raise RuntimeError("SMTP_HOST and SMTP_USER must be configured for email")

    def notify(self, papers: Iterable[Paper]) -> None:
        paper_list = list(papers)
        subject = f"论文更新通知 — {len(paper_list)} 篇匹配"
        html_body = _build_html(paper_list)
        _send_email(subject, html_body)

    def notify_no_match(self) -> None:
        _send_email("论文更新通知 — 今日无匹配", _build_no_match_html())

    def test(self) -> None:
        test_paper = Paper(
            title="测试论文 — Journal Notifier",
            authors=["journal-notifier"],
            abstract="这是一条测试邮件，用于验证邮件推送是否正常工作。",
            summary="这是一条测试邮件，用于验证邮件推送是否正常工作。",
            url="https://example.com/test",
            source="journal-notifier",
            published=datetime.now(timezone.utc),
        )
        _send_email("Journal Notifier 邮件测试", _build_html([test_paper]))
        logger.info("email test sent")
