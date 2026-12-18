"""
Transactional email rendering, SMTP delivery, and database email_logs tracking.
"""
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models.content_system import EmailLog

logger = get_logger("email")

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "emails"

_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def render_email_template(template_name: str, context: dict[str, Any]) -> str:
    """Render an HTML email template with fallback to generic.html."""
    filename = f"{template_name}.html"
    if not (TEMPLATES_DIR / filename).exists():
        filename = "generic.html"
    template = _jinja_env.get_template(filename)
    full_ctx = {"frontend_url": settings.FRONTEND_URL, **context}
    return template.render(**full_ctx)


def _sanitize_metadata(template_name: str, variables: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive secrets like raw OTPs or reset tokens before persisting logs."""
    redacted_keys = {"otp", "token", "reset_token", "password"}
    return {
        k: ("***" if k.lower() in redacted_keys else v)
        for k, v in variables.items()
    }


async def send_email(
    db: Optional[AsyncSession],
    *,
    to_email: str,
    subject: str,
    template_name: str,
    variables: Optional[dict[str, Any]] = None,
    to_name: Optional[str] = None,
) -> EmailLog:
    """Render and send an email (or record simulated delivery when SMTP disabled)."""
    vars_dict = dict(variables or {})
    vars_dict.setdefault("subject", subject)
    html_body = render_email_template(template_name, vars_dict)

    log_entry = EmailLog(
        to_email=to_email,
        to_name=to_name,
        template_name=template_name,
        subject=subject,
        status="queued",
        metadata_json=_sanitize_metadata(template_name, vars_dict),
    )

    if settings.SMTP_ENABLED and settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
        msg = EmailMessage()
        msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content("Please view this email in an HTML-capable client.")
        msg.add_alternative(html_body, subtype="html")
        try:
            await aiosmtplib.send(
                msg,
                hostname=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                username=settings.SMTP_USERNAME,
                password=settings.SMTP_PASSWORD,
                start_tls=settings.SMTP_USE_TLS,
                timeout=settings.SMTP_TIMEOUT,
            )
            log_entry.status = "sent"
            log_entry.sent_at = datetime.now(timezone.utc)
        except Exception as exc:
            log_entry.status = "failed"
            log_entry.error_message = str(exc)
            logger.error("email_send_failed", to_email=to_email, template=template_name, error=str(exc))
    else:
        log_entry.status = "sent"
        log_entry.sent_at = datetime.now(timezone.utc)
        logger.info(
            "email_simulated",
            to_email=to_email,
            template=template_name,
            subject=subject,
        )

    if db is not None:
        db.add(log_entry)

    return log_entry
