"""Notifications of the HR module."""

from __future__ import annotations

from uuid import uuid4

from fortunex.platform.identity.models import User
from fortunex.platform.notifications.domain.rules import Category
from fortunex.platform.notifications.services import Message, notify
from fortunex.platform.notifications.types import NotificationType, register_type

NEW_LOGIN = "hr.first_password"


def install() -> None:
    register_type(
        NotificationType(
            NEW_LOGIN,
            Category.SYSTEM,
            "New first password for your login",
            "An administrator gave you a new first password. Your old one stopped working.",
            email_default=True,
            email_mandatory=True,
        )
    )


def tell_about_first_password(user: User, by: str) -> None:
    """So that nobody's login is taken over unnoticed. The password itself is never sent."""
    notify(
        Message(
            type_code=NEW_LOGIN,
            recipient_ids=(user.pk,),
            title="A new first password was made for your login",
            body=f"By {by}. If you did not ask for it, tell IT and Management at once.",
            link="/notifications",
            dedupe_key=f"first-password:{uuid4()}",
            subject_type="identity.user",
            subject_id=user.pk,
        )
    )
