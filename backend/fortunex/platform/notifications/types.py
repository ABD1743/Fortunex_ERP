"""Registry of notification types. Each producing module registers its own in ``AppConfig.ready()``."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from fortunex.platform.notifications.domain.rules import TYPE_CODE, Category
from fortunex.shared_kernel.domain.errors import ValidationFailed


class UnknownNotificationType(ValidationFailed):
    code = "notification_type_unknown"
    default_message = "This notification type is not registered."


@dataclass(frozen=True, slots=True)
class NotificationType:
    code: str
    category: Category
    label: str
    description: str
    #: E-mail is sent unless the user turned it off.
    email_default: bool = True
    #: E-mail is always sent; the user cannot turn it off (for example an escalation).
    email_mandatory: bool = False

    def __post_init__(self) -> None:
        if not TYPE_CODE.match(self.code):
            raise ValueError(f"Invalid notification type code {self.code!r} (expected 'module.event')")
        if not self.label.strip():
            raise ValueError("A notification type needs a label")
        if self.email_mandatory and not self.email_default:
            raise ValueError("A mandatory e-mail type must send e-mail by default")


_types: dict[str, NotificationType] = {}
_lock = threading.Lock()


def register_type(kind: NotificationType) -> None:
    """Register a type. Registering the same definition again is harmless; a different one is refused."""
    with _lock:
        existing = _types.get(kind.code)
        if existing is not None and existing != kind:
            raise ValueError(f"Notification type {kind.code!r} is already registered differently")
        _types[kind.code] = kind


def unregister_type(code: str) -> None:
    """For tests."""
    with _lock:
        _types.pop(code, None)


def get_type(code: str) -> NotificationType:
    try:
        return _types[code]
    except KeyError:
        raise UnknownNotificationType(f"Notification type {code!r} is not registered.") from None


def all_types() -> list[NotificationType]:
    return sorted(_types.values(), key=lambda t: (t.category.value, t.label))
