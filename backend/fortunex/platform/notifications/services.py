"""Notification services: create notifications for producers, read and preference changes for users,
and the dispatch of e-mail deliveries.

``notify()`` runs inside the producer's transaction and never calls a network service. E-mail is
sent later by :func:`dispatch_due` (job ``dispatch_notifications``), at least once.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.utils import timezone

from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.notifications.channels.base import (
    EmailMessage,
    PermanentDeliveryError,
    TemporaryDeliveryError,
    get_email_sender,
)
from fortunex.platform.notifications.domain.rules import (
    DEDUPE_KEY,
    DELIVERY_RETENTION,
    MAX_ATTEMPTS,
    MAX_BODY,
    MAX_ERROR,
    MAX_TITLE,
    READ_RETENTION,
    UNREAD_RETENTION,
    Channel,
    DeliveryStatus,
    is_internal_link,
    retry_delay,
)
from fortunex.platform.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
)
from fortunex.platform.notifications.types import NotificationType, all_types, get_type
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import (
    AuthenticationRequired,
    BusinessRuleViolation,
    NotFound,
)

logger = logging.getLogger(__name__)


class MandatoryEmail(BusinessRuleViolation):
    code = "notification_email_mandatory"
    default_message = "E-mail cannot be turned off for this kind of notification."


# --- producing -------------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class Message:
    """What a producer wants to tell its recipients. Text is plain; links are web-app paths."""

    type_code: str
    recipient_ids: Iterable[UUID]
    title: str
    dedupe_key: str
    body: str = ""
    link: str = ""
    company_id: UUID | None = None
    subject_type: str = ""
    subject_id: UUID | None = None


@dataclass(frozen=True)
class NotifyResult:
    created: int = 0
    duplicates: int = 0
    skipped: tuple[UUID, ...] = field(default_factory=tuple)
    emails: int = 0


def _clip(text: str, limit: int, *, one_line: bool) -> str:
    text = " ".join(text.split()) if one_line else text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _with_company_access(user_ids: set[UUID], company_id: UUID) -> set[UUID]:
    today = timezone.localdate()
    return set(
        UserCompanyAccess.objects.filter(user_id__in=user_ids, company_id=company_id, valid_from__lte=today)
        .exclude(valid_to__lt=today)
        .values_list("user_id", flat=True)
    )


def _email_wanted(kind: NotificationType, user_ids: set[UUID]) -> set[UUID]:
    if kind.email_mandatory:
        return set(user_ids)
    choices = dict(
        NotificationPreference.objects.filter(
            user_id__in=user_ids, type_code=kind.code, channel=Channel.EMAIL
        ).values_list("user_id", "enabled")
    )
    return {u for u in user_ids if choices.get(u, kind.email_default)}


def notify(message: Message) -> NotifyResult:
    """Create one notification per eligible recipient, plus an e-mail delivery where wanted.

    Must run inside the producer's transaction. Recipients who are inactive, service accounts,
    outside the current group or without access to ``company_id`` are skipped (and logged). A
    repeated ``dedupe_key`` for the same recipient is ignored.
    """
    kind = get_type(message.type_code)
    if not DEDUPE_KEY.match(message.dedupe_key):
        raise ValueError(f"Invalid dedupe_key {message.dedupe_key!r}")
    if not is_internal_link(message.link):
        raise ValueError(f"Notification links must be web-app paths, got {message.link!r}")
    title = _clip(message.title, MAX_TITLE, one_line=True)
    if not title:
        raise ValueError("A notification needs a title")
    body = _clip(message.body, MAX_BODY, one_line=False)

    wanted = set(message.recipient_ids)
    if not wanted:
        return NotifyResult()
    ctx = current_context()
    users = {
        u.id: u
        for u in User.objects.filter(id__in=wanted, is_active=True, is_service_account=False).only(
            "id", "group_id", "email"
        )
    }
    if ctx is not None and ctx.group_id is not None:
        users = {uid: u for uid, u in users.items() if u.group_id == ctx.group_id}
    eligible = set(users)
    if message.company_id is not None and eligible:
        eligible &= _with_company_access(eligible, message.company_id)
    skipped = tuple(sorted(wanted - eligible))
    if skipped:
        logger.warning(
            "Notification %s not sent to %d recipient(s): inactive, service account or no access",
            kind.code,
            len(skipped),
            extra={"notification_type": kind.code, "skipped": [str(s) for s in skipped]},
        )
    if not eligible:
        return NotifyResult(skipped=skipped)

    actor = ctx.user_id if ctx is not None else None  # bulk_create skips BaseModel.save()
    rows = [
        Notification(
            created_by_id=actor,
            updated_by_id=actor,
            group_id=users[uid].group_id,
            company_id=message.company_id,
            recipient_id=uid,
            type_code=kind.code,
            category=kind.category.value,
            title=title,
            body=body,
            link=message.link,
            subject_type=message.subject_type,
            subject_id=message.subject_id,
            dedupe_key=message.dedupe_key,
        )
        for uid in sorted(eligible)
    ]
    Notification.objects.bulk_create(rows, ignore_conflicts=True)
    # ON CONFLICT DO NOTHING: only rows that really went in can be read back by their ids.
    created: dict[UUID, UUID] = dict(
        Notification.objects.filter(id__in=[r.id for r in rows]).values_list("id", "recipient_id")
    )

    emails = 0
    if created and get_email_sender() is not None:
        email_to = _email_wanted(kind, set(created.values()))
        deliveries = [
            NotificationDelivery(
                created_by_id=actor,
                updated_by_id=actor,
                group_id=users[rid].group_id,
                notification_id=n_id,
                channel=Channel.EMAIL.value,
                address=users[rid].email or "",
            )
            for n_id, rid in created.items()
            if rid in email_to and users[rid].email
        ]
        NotificationDelivery.objects.bulk_create(deliveries)
        emails = len(deliveries)

    return NotifyResult(
        created=len(created), duplicates=len(rows) - len(created), skipped=skipped, emails=emails
    )


# --- reading ---------------------------------------------------------------------------------------


def _me() -> UUID:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx.user_id


def my_notifications() -> QuerySet[Notification]:
    """The caller's notifications, newest first (RLS also hides other people's)."""
    return Notification.objects.filter(recipient_id=_me()).order_by("-created_at", "-id")


def unread_count() -> int:
    return my_notifications().filter(read_at__isnull=True).count()


def mark_read(notification_id: UUID) -> Notification:
    me = _me()
    with transaction.atomic():
        updated = Notification.objects.filter(
            id=notification_id, recipient_id=me, read_at__isnull=True
        ).update(read_at=timezone.now(), updated_at=timezone.now(), row_version=F("row_version") + 1)
        try:
            notification = Notification.objects.get(id=notification_id, recipient_id=me)
        except Notification.DoesNotExist:
            raise NotFound("Notification not found.") from None
    if updated:
        logger.debug("Notification %s marked read", notification_id)
    return notification


def mark_all_read(category: str | None = None) -> int:
    now = timezone.now()
    qs = my_notifications().filter(read_at__isnull=True)
    if category:
        qs = qs.filter(category=category)
    return qs.update(read_at=now, updated_at=now, row_version=F("row_version") + 1)


# --- preferences -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class PreferenceView:
    kind: NotificationType
    email: bool


def my_preferences() -> list[PreferenceView]:
    me = _me()
    chosen = dict(
        NotificationPreference.objects.filter(user_id=me, channel=Channel.EMAIL).values_list(
            "type_code", "enabled"
        )
    )
    return [
        PreferenceView(kind, True if kind.email_mandatory else chosen.get(kind.code, kind.email_default))
        for kind in all_types()
    ]


def set_preferences(changes: Sequence[tuple[str, bool]]) -> list[PreferenceView]:
    """Set the e-mail choice per type. Mandatory types refuse ``False``. All or nothing."""
    me = _me()
    ctx = current_context()
    group_id = ctx.group_id if ctx else None
    if group_id is None:
        group_id = User.objects.values_list("group_id", flat=True).get(id=me)
    with transaction.atomic():
        for code, enabled in changes:
            kind = get_type(code)
            if kind.email_mandatory and not enabled:
                raise MandatoryEmail(details={code: ["E-mail is mandatory for this notification."]})
            NotificationPreference.objects.update_or_create(
                user_id=me,
                type_code=code,
                channel=Channel.EMAIL.value,
                defaults={"enabled": enabled, "group_id": group_id},
            )
    return my_preferences()


# --- dispatch (job) --------------------------------------------------------------------------------


@dataclass
class DispatchResult:
    sent: int = 0
    retried: int = 0
    failed: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _absolute(link: str) -> str:
    base = str(settings.FORTUNEX["WEB_BASE_URL"]).rstrip("/")
    return f"{base}{link}" if link else base


def _email_for(n: Notification) -> EmailMessage:
    url = _absolute(n.link)
    return EmailMessage(
        to=n.recipient.email or "",
        subject=n.title,
        title=n.title,
        body=n.body,
        url=url,
        reference=str(n.id),
    )


def _claim_due(now: datetime) -> NotificationDelivery | None:
    return (
        NotificationDelivery.objects.select_for_update(skip_locked=True)
        .filter(status=DeliveryStatus.PENDING, next_attempt_at__lte=now)
        .order_by("next_attempt_at", "id")
        .first()
    )


def _process_one(now: datetime, result: DispatchResult) -> bool:
    """Send one due delivery in its own transaction. Returns False when nothing is due."""
    sender = get_email_sender()
    with transaction.atomic():
        delivery = _claim_due(now)
        if delivery is None:
            return False
        notification = Notification.objects.select_related("recipient").get(id=delivery.notification_id)
        recipient = notification.recipient
        delivery.attempts += 1
        delivery.last_attempt_at = timezone.now()
        update = ["attempts", "last_attempt_at", "status", "next_attempt_at", "sent_at", "last_error"]

        if sender is None or not recipient.is_active or not recipient.email:
            delivery.status = DeliveryStatus.SKIPPED
            delivery.last_error = "Recipient is no longer active"
            result.skipped += 1
        else:
            try:
                sender.send(_email_for(notification))
            except PermanentDeliveryError as exc:
                delivery.status = DeliveryStatus.FAILED
                delivery.last_error = str(exc)[:MAX_ERROR]
                result.failed += 1
                result.errors.append(f"{delivery.id}: {exc}")
            except TemporaryDeliveryError as exc:
                delivery.last_error = str(exc)[:MAX_ERROR]
                if delivery.attempts >= MAX_ATTEMPTS:
                    delivery.status = DeliveryStatus.FAILED
                    result.failed += 1
                    result.errors.append(f"{delivery.id}: gave up after {delivery.attempts} attempts: {exc}")
                else:
                    delivery.next_attempt_at = timezone.now() + retry_delay(
                        delivery.attempts, exc.retry_after
                    )
                    result.retried += 1
            else:
                delivery.status = DeliveryStatus.SENT
                delivery.sent_at = timezone.now()
                delivery.last_error = ""
                result.sent += 1
        delivery.save(update_fields=update)
    return True


def dispatch_due(*, now: datetime | None = None, batch: int | None = None) -> DispatchResult:
    """Send due e-mail deliveries, one transaction each. Safe to run in parallel (SKIP LOCKED)."""
    result = DispatchResult()
    if get_email_sender() is None:
        return result
    limit = batch or int(settings.FORTUNEX["NOTIFY_DISPATCH_BATCH"])
    moment = now or timezone.now()
    for _ in range(limit):
        try:
            if not _process_one(moment, result):
                break
        except Exception as exc:  # one broken row must not stop the others
            logger.exception("Notification dispatch failed")
            result.errors.append(f"unexpected: {type(exc).__name__}")
            break
    return result


@dataclass(frozen=True)
class PurgeResult:
    notifications: int
    deliveries: int


def purge(*, now: datetime | None = None) -> PurgeResult:
    """Delete old notifications and deliveries (owner role; retention in domain.rules)."""
    moment = now or timezone.now()
    with transaction.atomic():
        deliveries, _ = NotificationDelivery.objects.filter(
            ~Q(status=DeliveryStatus.PENDING), created_at__lt=moment - DELIVERY_RETENTION
        ).delete()
        old = Notification.objects.filter(
            Q(read_at__isnull=False, read_at__lt=moment - READ_RETENTION)
            | Q(created_at__lt=moment - UNREAD_RETENTION)
        ).exclude(deliveries__status=DeliveryStatus.PENDING)
        notifications = old.count()
        NotificationDelivery.objects.filter(notification__in=old).delete()
        old.delete()
    return PurgeResult(notifications=notifications, deliveries=deliveries)


__all__ = [
    "DispatchResult",
    "MandatoryEmail",
    "Message",
    "NotifyResult",
    "PreferenceView",
    "PurgeResult",
    "dispatch_due",
    "mark_all_read",
    "mark_read",
    "my_notifications",
    "my_preferences",
    "notify",
    "purge",
    "set_preferences",
    "unread_count",
]
