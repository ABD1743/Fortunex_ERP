"""E-mail channel port: the message, the errors a sender may raise, and the configured sender."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from django.conf import settings
from django.utils.html import format_html
from django.utils.module_loading import import_string


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    title: str
    body: str
    url: str
    #: Notification id, sent as a header so a message can be traced back.
    reference: str

    def text(self) -> str:
        parts = [self.title, "", self.body] if self.body else [self.title]
        parts += ["", f"Open in Fortunex ERP: {self.url}", "", _FOOTER]
        return "\n".join(parts)

    def html(self) -> str:
        """Plain, escaped HTML. Nothing from the notification is trusted as markup."""
        paragraphs = format_html(
            "".join('<p style="margin:0 0 12px">{}</p>' for _ in self._lines()), *self._lines()
        )
        return format_html(
            '<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#242424;max-width:600px">'
            '<p style="margin:0 0 12px;font-size:16px;font-weight:600">{}</p>{}'
            '<p style="margin:16px 0"><a href="{}" style="background:#0f6cbd;color:#fff;padding:8px 16px;'
            'border-radius:4px;text-decoration:none">Open in Fortunex ERP</a></p>'
            '<p style="margin:24px 0 0;font-size:12px;color:#616161">{}</p></div>',
            self.title,
            paragraphs,
            self.url,
            _FOOTER,
        )

    def _lines(self) -> list[str]:
        return [line for line in self.body.splitlines() if line.strip()]


_FOOTER = (
    "You receive this because of your work in Fortunex ERP. "
    "Choose which e-mails you get under Settings › Notifications."
)


class DeliveryError(Exception):
    """A message could not be delivered. The text is stored on the delivery; it must hold no secrets."""


class TemporaryDeliveryError(DeliveryError):
    """Worth trying again later (throttling, server error, network)."""

    def __init__(self, message: str, *, retry_after: timedelta | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class PermanentDeliveryError(DeliveryError):
    """Trying again cannot help (bad address, missing permission, mailbox not found)."""


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


_lock = threading.Lock()
_cache: dict[str, EmailSender | None] = {}


def get_email_sender() -> EmailSender | None:
    """The sender named in FORTUNEX['EMAIL_SENDER'], or None when e-mail is not configured."""
    path = str(settings.FORTUNEX.get("EMAIL_SENDER") or "")
    if not path:
        return None
    with _lock:
        if path not in _cache:
            _cache[path] = import_string(path)()
        return _cache[path]


def reset_email_sender_cache() -> None:
    """For tests and settings changes."""
    with _lock:
        _cache.clear()
