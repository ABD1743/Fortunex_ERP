"""Notification rules without framework code: categories, channels, delivery states and retry timing."""

from __future__ import annotations

import re
from datetime import timedelta
from enum import StrEnum


class Category(StrEnum):
    APPROVAL = "APPROVAL"
    AI = "AI"
    SYSTEM = "SYSTEM"


class Channel(StrEnum):
    """Channels with a delivery row. The in-app inbox is the notification row itself."""

    EMAIL = "EMAIL"


class DeliveryStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


TYPE_CODE = re.compile(r"^[a-z][a-z0-9_]{1,29}\.[a-z][a-z0-9_]{1,49}$")
DEDUPE_KEY = re.compile(r"^[\w.:\-]{1,200}$")
MAX_TITLE = 200
MAX_BODY = 2000
MAX_LINK = 500
MAX_ERROR = 300
_FORBIDDEN_LINK_CHARS = frozenset({chr(92), chr(13), chr(10), chr(9), chr(32)})  # \ CR LF TAB space

#: Wait before attempt n+1 after a temporary failure; the last entry is used once the list runs out.
RETRY_DELAYS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(minutes=60),
    timedelta(minutes=240),
)
MAX_ATTEMPTS = 6
MAX_RETRY_AFTER = timedelta(hours=6)

READ_RETENTION = timedelta(days=180)
UNREAD_RETENTION = timedelta(days=365)
DELIVERY_RETENTION = timedelta(days=90)


def retry_delay(attempts: int, retry_after: timedelta | None = None) -> timedelta:
    """Delay before the next try after ``attempts`` failed tries (1-based). Honours a longer Retry-After."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    delay = RETRY_DELAYS[min(attempts, len(RETRY_DELAYS)) - 1]
    if retry_after is not None and retry_after > delay:
        delay = min(retry_after, MAX_RETRY_AFTER)
    return delay


def is_internal_link(link: str) -> bool:
    """Links are paths inside the web app: '/approvals/…'. No scheme, host or protocol-relative '//'."""
    if link == "":
        return True
    if len(link) > MAX_LINK or not link.startswith("/") or link.startswith("//"):
        return False
    return not any(ch in link for ch in _FORBIDDEN_LINK_CHARS)
