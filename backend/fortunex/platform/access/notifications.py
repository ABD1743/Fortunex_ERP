"""Notifications of the access module."""

from __future__ import annotations

from fortunex.platform.notifications.domain.rules import Category
from fortunex.platform.notifications.types import NotificationType, register_type

EMERGENCY_GRANT = "access.emergency_grant"

TYPES = (
    NotificationType(
        EMERGENCY_GRANT,
        Category.SYSTEM,
        "Role given or ended in an emergency",
        "Someone with database access changed a role outside the normal approval.",
        email_default=True,
        email_mandatory=True,
    ),
)


def install() -> None:
    for kind in TYPES:
        register_type(kind)
