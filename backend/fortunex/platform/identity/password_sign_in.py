"""Sign-in with an ID and a password, beside Microsoft Entra ID (docs/modules/people-and-sign-in.md).

For people without a Microsoft mailbox of their own, and for installations without Entra ID. Off
unless ``PASSWORD_SIGN_IN`` is set. How it protects accounts:

* Passwords are stored as slow one-way hashes and never appear in logs or in the audit trail.
* An administrator hands out a random *first password*. It only lets the person choose their own and
  runs out after some days.
* After five wrong tries the login is locked for a quarter of an hour. Every refusal looks and takes
  the same, so nobody learns which IDs exist.
* A session is a random token of which only the fingerprint is stored. It ends when unused, after a
  working day, on sign-out, when the password changes and when the account is disabled.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NoReturn

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from fortunex.platform.audit import writer
from fortunex.platform.identity.models import SignInCredential, SignInSession, User
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    AuthenticationRequired,
    NotFound,
    ValidationFailed,
)

TOKEN_PREFIX = "fxs_"  # noqa: S105 (tells our tokens from Microsoft's)
MAX_TRIES = 5
LOCKED_FOR = timedelta(minutes=15)
SEEN_RESOLUTION = timedelta(minutes=5)
#: Without letters and digits that look alike: people type it from a piece of paper.
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


class SignInRefused(AuthenticationRequired):
    code = "sign_in_refused"
    default_message = (
        "The ID or the password is wrong. After several wrong tries the login is locked for 15 minutes."
    )


class FirstPasswordExpired(AccessDenied):
    code = "first_password_expired"
    default_message = "This first password has run out. Ask the ERP administrator for a new one."


class PasswordChangeRequired(AccessDenied):
    code = "password_change_required"
    default_message = "Choose your own password to go on."


class AccountDisabled(AccessDenied):
    code = "user_inactive"
    default_message = "Your Fortunex ERP account is disabled."


class SessionEnded(AuthenticationRequired):
    code = "session_ended"
    default_message = "Your session has ended. Sign in again."


@dataclass(frozen=True, slots=True)
class NewSession:
    token: str
    expires_at: datetime
    user: User


def require_enabled() -> None:
    if not settings.FORTUNEX["PASSWORD_SIGN_IN"]:
        raise NotFound("Sign-in with a password is not used here.")


def find_by_login(login: str) -> User | None:
    """By employee ID (the sign-in name) or by e-mail address."""
    text = login.strip()
    if not text:
        return None
    if "@" in text:
        return User.objects.filter(email=text.lower()).first()
    return User.objects.filter(sign_in_name=text.upper()).first()


def sign_in(login: str, password: str) -> NewSession:
    """Runs in the request's transaction: a refusal is raised, and the count of wrong tries stays."""
    user, credential = _verify(login, password)
    if credential.must_change:
        raise PasswordChangeRequired()
    return _start_session(user)


def change_password(login: str, current: str, new: str) -> NewSession:
    """The person's own change, from a first password or from their old one. Ends other sessions."""
    user, credential = _verify(login, current)
    if check_password(new, user.password):
        raise ValidationFailed(details={"new_password": ["Choose a password you have not used before."]})
    try:
        validate_password(new, user)
    except ValidationError as exc:
        raise ValidationFailed(details={"new_password": list(exc.messages)}) from exc
    _store(user, credential, new, first_until=None)
    _audit(user, "PASSWORD_CHANGED")
    return _start_session(user)


@transaction.atomic
def issue_first_password(user: User) -> tuple[str, datetime]:
    """A new random password that only serves to choose one's own. Returned once, stored nowhere.

    The caller checks who may do this and tells the person.
    """
    if user.is_service_account:
        raise AccessDenied("A service account has no password.")
    if not user.is_active:
        raise AccountDisabled("The account is disabled. Enable it first.")
    password = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(4))
    until = timezone.now() + timedelta(days=settings.FORTUNEX["FIRST_PASSWORD_DAYS"])
    SignInCredential.objects.get_or_create(user=user)
    credential = SignInCredential.objects.select_for_update().get(user=user)
    _store(user, credential, password, first_until=until)
    _audit(user, "FIRST_PASSWORD_ISSUED")
    return password, until


def user_of_session(token: str) -> User:
    now = timezone.now()
    row = (
        SignInSession.objects.select_related("user")
        .filter(token_hash=_fingerprint(token), ended_at__isnull=True, expires_at__gt=now)
        .first()
    )
    idle = timedelta(minutes=settings.FORTUNEX["SIGN_IN_IDLE_MINUTES"])
    if row is None or now - row.last_used_at > idle or not settings.FORTUNEX["PASSWORD_SIGN_IN"]:
        raise SessionEnded()
    if not row.user.is_active:
        raise AccountDisabled()
    if now - row.last_used_at > SEEN_RESOLUTION:
        SignInSession.objects.filter(pk=row.pk).update(last_used_at=now)
    return row.user


def sign_out(token: str) -> None:
    SignInSession.objects.filter(token_hash=_fingerprint(token), ended_at__isnull=True).update(
        ended_at=timezone.now()
    )


def end_sessions(user: User) -> None:
    SignInSession.objects.filter(user=user, ended_at__isnull=True).update(ended_at=timezone.now())


def _verify(login: str, password: str) -> tuple[User, SignInCredential]:
    require_enabled()
    user = find_by_login(login)
    # Locked while it is judged, so tries sent at the same moment are counted one by one.
    credential = SignInCredential.objects.select_for_update().filter(user=user).first() if user else None
    now = timezone.now()
    if user is None or credential is None or (credential.locked_until and credential.locked_until > now):
        _refuse_after_the_same_work(password)
    if not check_password(password, user.password):
        credential.failed_tries += 1
        if credential.failed_tries >= MAX_TRIES:
            credential.failed_tries = 0
            credential.locked_until = now + LOCKED_FOR
            _audit(user, "SIGN_IN_LOCKED")
        else:
            _audit(user, "SIGN_IN_REFUSED")
        credential.save(update_fields=["failed_tries", "locked_until"])
        raise SignInRefused()
    # From here on the caller has proved who they are and may be told what is wrong.
    if not user.is_active or user.is_service_account:
        raise AccountDisabled()
    if credential.must_change and (credential.expires_at is None or credential.expires_at <= now):
        raise FirstPasswordExpired()
    if credential.failed_tries or credential.locked_until:
        credential.failed_tries, credential.locked_until = 0, None
        credential.save(update_fields=["failed_tries", "locked_until"])
    return user, credential


def _refuse_after_the_same_work(password: str) -> NoReturn:
    make_password(password)
    raise SignInRefused()


def _store(user: User, credential: SignInCredential, password: str, *, first_until: datetime | None) -> None:
    # Not through save(): the hash is no business data, and must not collide with an open user record.
    user.password = make_password(password)
    User.objects.filter(pk=user.pk).update(password=user.password)
    credential.must_change = first_until is not None
    credential.expires_at = first_until
    credential.password_set_at = timezone.now()
    credential.failed_tries, credential.locked_until = 0, None
    credential.save()
    end_sessions(user)


def _start_session(user: User) -> NewSession:
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = timezone.now()
    ctx = current_context()
    row = SignInSession.objects.create(
        user=user,
        token_hash=_fingerprint(token),
        created_at=now,
        last_used_at=now,
        expires_at=now + timedelta(hours=settings.FORTUNEX["SIGN_IN_MAX_HOURS"]),
        ip_address=(ctx.ip_address if ctx else None) or "",
        user_agent=(ctx.user_agent if ctx else None) or "",
    )
    _audit(user, "SIGNED_IN")
    return NewSession(token, row.expires_at, user)


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _audit(user: User, action: str) -> None:
    writer.record(action=action, entity_type="identity.user", entity_id=str(user.pk), group_id=user.group_id)
