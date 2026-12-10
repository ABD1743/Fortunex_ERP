"""Notification API shapes."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from fortunex.platform.notifications.models import (
    CATEGORY_CHOICES,
    CHANNEL_CHOICES,
    DELIVERY_STATUS_CHOICES,
    Notification,
    NotificationDelivery,
)
from fortunex.platform.notifications.services import PreferenceView


class NotificationSerializer(serializers.ModelSerializer[Notification]):
    category = serializers.ChoiceField(choices=CATEGORY_CHOICES, read_only=True)
    is_read = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            "id",
            "type_code",
            "category",
            "title",
            "body",
            "link",
            "company_id",
            "subject_type",
            "subject_id",
            "created_at",
            "read_at",
            "is_read",
        )
        read_only_fields = fields

    def get_is_read(self, obj: Notification) -> bool:
        return obj.read_at is not None


class SummarySerializer(serializers.Serializer[dict[str, Any]]):
    unread = serializers.IntegerField(min_value=0)


class ReadAllSerializer(serializers.Serializer[dict[str, Any]]):
    category = serializers.ChoiceField(choices=CATEGORY_CHOICES, required=False)


class ReadAllResultSerializer(serializers.Serializer[dict[str, Any]]):
    updated = serializers.IntegerField(min_value=0)


class PreferenceSerializer(serializers.Serializer[PreferenceView]):
    type_code = serializers.CharField(source="kind.code")
    category = serializers.ChoiceField(choices=CATEGORY_CHOICES, source="kind.category")
    type_label = serializers.CharField(source="kind.label")
    description = serializers.CharField(source="kind.description")
    email = serializers.BooleanField()
    email_mandatory = serializers.BooleanField(source="kind.email_mandatory")


class PreferenceChangeSerializer(serializers.Serializer[dict[str, Any]]):
    type_code = serializers.CharField(max_length=80)
    email = serializers.BooleanField()


class PreferenceUpdateSerializer(serializers.Serializer[dict[str, Any]]):
    preferences = PreferenceChangeSerializer(many=True, allow_empty=False)

    def validate_preferences(self, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(value) > 100:
            raise serializers.ValidationError("At most 100 preferences per request.")
        codes = [item["type_code"] for item in value]
        if len(codes) != len(set(codes)):
            raise serializers.ValidationError("Each notification type may appear only once.")
        return value


class DeliverySerializer(serializers.ModelSerializer[NotificationDelivery]):
    channel = serializers.ChoiceField(choices=CHANNEL_CHOICES, read_only=True)
    status = serializers.ChoiceField(choices=DELIVERY_STATUS_CHOICES, read_only=True)
    type_code = serializers.CharField(source="notification.type_code", read_only=True)
    title = serializers.CharField(source="notification.title", read_only=True)

    class Meta:
        model = NotificationDelivery
        fields = (
            "id",
            "notification_id",
            "type_code",
            "title",
            "channel",
            "address",
            "status",
            "attempts",
            "next_attempt_at",
            "last_attempt_at",
            "sent_at",
            "last_error",
            "created_at",
        )
        read_only_fields = fields
