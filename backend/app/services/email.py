"""Lightweight SMTP email sender for password resets and notifications."""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)


def _send_sync(to_email: str, subject: str, body_text: str) -> bool:
    if not settings.smtp_host:
        log.warning("email.skipped_no_smtp", to=to_email, subject=subject)
        return False
    sender = settings.mail_from or settings.smtp_user or f"noreply@{settings.app_name.lower()}.local"
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body_text)

    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
    return True


async def send_email(to_email: str, subject: str, body_text: str) -> bool:
    try:
        return await asyncio.to_thread(_send_sync, to_email, subject, body_text)
    except Exception as exc:
        log.error("email.send_failed", to=to_email, subject=subject, error=str(exc))
        return False
