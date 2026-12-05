"""Optional Resend email for report + inspo list links."""

from __future__ import annotations

import logging
from typing import Protocol

from reelscan.config import Settings

log = logging.getLogger(__name__)


class EmailClient(Protocol):
    def send(self, *, to: str, subject: str, html: str) -> None: ...


class ResendClient:
    def __init__(self, api_key: str, from_addr: str):
        self.api_key = api_key
        self.from_addr = from_addr

    def send(self, *, to: str, subject: str, html: str) -> None:
        import resend

        resend.api_key = self.api_key
        resend.Emails.send(
            {
                "from": self.from_addr,
                "to": [to],
                "subject": subject,
                "html": html,
            }
        )


def make_email_client(settings: Settings) -> EmailClient | None:
    if not settings.resend_api_key or not settings.email_from:
        return None
    return ResendClient(settings.resend_api_key, settings.email_from)


def send_report_email(
    client: EmailClient | None,
    *,
    settings: Settings,
    email: str,
    report_url: str,
    inspo_url: str,
) -> None:
    if client is None:
        return
    html = (
        "<p>Your Reel Breakdown is ready.</p>"
        f'<p><a href="{report_url}">Open your report</a></p>'
        f'<p>Your inspiration list: <a href="{inspo_url}">{inspo_url}</a></p>'
    )
    try:
        client.send(
            to=email,
            subject="Your Reel Breakdown is ready",
            html=html,
        )
    except Exception:
        log.exception("failed to send report email to %s", email)


def public_base(settings: Settings) -> str:
    return (settings.public_base_url or settings.base_url).rstrip("/")
