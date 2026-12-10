"""Notification tables (schema ``core``, database design §7.17).

* ``core.notification``: one row per recipient per event. It is the in-app inbox. Row-level
  security lets a user see and update only their own rows, for companies they can still access.
* ``core.notification_delivery``: the outbox for external channels (e-mail), processed by
  ``dispatch_notifications``.
* ``core.notification_preference``: a user's choice per type and channel.

All three are high-volume technical tables with their own trail (delivery log), so they are not
written to the general audit log.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from fortunex.platform.notifications.domain.rules import (
    MAX_BODY,
    MAX_ERROR,
    MAX_LINK,
    MAX_TITLE,
    Category,
    Channel,
    DeliveryStatus,
)
from fortunex.shared_kernel.infrastructure.models import GroupScopedModel, schema_table


def _choices(enum: type) -> list[tuple[str, str]]:
    return [(m.value, m.value.replace("_", " ").capitalize()) for m in enum]  # type: ignore[attr-defined]


def _in(field: str, enum: type) -> Q:
    return Q(**{f"{field}__in": [m.value for m in enum]})  # type: ignore[attr-defined]


CATEGORY_CHOICES = _choices(Category)
CHANNEL_CHOICES = _choices(Channel)
DELIVERY_STATUS_CHOICES = _choices(DeliveryStatus)
TYPE_CODE_SQL = r"^[a-z][a-z0-9_]{1,29}\.[a-z][a-z0-9_]{1,49}$"


class Notification(GroupScopedModel):
    audit_enabled = False

    company = models.ForeignKey(
        "tenancy.Company",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="company_id",
        help_text="Company the message is about; empty for group-wide messages",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", db_column="recipient_id"
    )
    type_code = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    title = models.CharField(max_length=MAX_TITLE)
    body = models.TextField(max_length=MAX_BODY, blank=True, default="")
    link = models.CharField(max_length=MAX_LINK, blank=True, default="")
    subject_type = models.CharField(max_length=60, blank=True, default="")
    subject_id = models.UUIDField(null=True, blank=True)
    dedupe_key = models.CharField(max_length=200)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "notification")
        constraints = [
            models.UniqueConstraint(fields=["recipient", "dedupe_key"], name="notification_dedupe_uq"),
            models.CheckConstraint(condition=_in("category", Category), name="notification_category_chk"),
            models.CheckConstraint(condition=Q(type_code__regex=TYPE_CODE_SQL), name="notification_type_chk"),
            models.CheckConstraint(condition=~Q(title=""), name="notification_title_chk"),
            models.CheckConstraint(
                condition=Q(link="") | (Q(link__startswith="/") & ~Q(link__startswith="//")),
                name="notification_link_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "-created_at"], name="notification_inbox_ix"),
            models.Index(
                fields=["recipient"], name="notification_unread_ix", condition=Q(read_at__isnull=True)
            ),
            models.Index(fields=["created_at"], name="notification_created_ix"),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.type_code} → {self.recipient_id}"


class NotificationDelivery(GroupScopedModel):
    audit_enabled = False

    notification = models.ForeignKey(
        Notification, on_delete=models.CASCADE, related_name="deliveries", db_column="notification_id"
    )
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES)
    address = models.CharField(max_length=254, help_text="Recipient address when the delivery was created")
    status = models.CharField(max_length=20, choices=DELIVERY_STATUS_CHOICES, default=DeliveryStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=MAX_ERROR, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "notification_delivery")
        constraints = [
            models.UniqueConstraint(fields=["notification", "channel"], name="notification_delivery_uq"),
            models.CheckConstraint(
                condition=_in("channel", Channel), name="notification_delivery_channel_chk"
            ),
            models.CheckConstraint(
                condition=_in("status", DeliveryStatus), name="notification_delivery_status_chk"
            ),
            models.CheckConstraint(
                condition=~Q(status=DeliveryStatus.SENT) | Q(sent_at__isnull=False),
                name="notification_delivery_sent_chk",
            ),
        ]
        indexes = [
            models.Index(
                fields=["next_attempt_at"],
                name="notification_delivery_due_ix",
                condition=Q(status=DeliveryStatus.PENDING),
            ),
            models.Index(fields=["status", "-created_at"], name="notification_delivery_log_ix"),
        ]
        ordering = ["-created_at"]


class NotificationPreference(GroupScopedModel):
    audit_enabled = False

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", db_column="user_id"
    )
    type_code = models.CharField(max_length=80)
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES)
    enabled = models.BooleanField()

    class Meta:
        db_table = schema_table("core", "notification_preference")
        constraints = [
            models.UniqueConstraint(
                fields=["user", "type_code", "channel"], name="notification_preference_uq"
            ),
            models.CheckConstraint(
                condition=_in("channel", Channel), name="notification_preference_channel_chk"
            ),
            models.CheckConstraint(
                condition=Q(type_code__regex=TYPE_CODE_SQL), name="notification_preference_type_chk"
            ),
        ]
