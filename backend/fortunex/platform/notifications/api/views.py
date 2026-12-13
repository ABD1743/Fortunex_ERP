"""Notification API: my inbox, read state, my e-mail preferences, and the delivery log for support."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.platform.notifications import services
from fortunex.platform.notifications.api.serializers import (
    DeliverySerializer,
    NotificationSerializer,
    PreferenceSerializer,
    PreferenceUpdateSerializer,
    ReadAllResultSerializer,
    ReadAllSerializer,
    SummarySerializer,
)
from fortunex.platform.notifications.domain.rules import Category, Channel, DeliveryStatus
from fortunex.platform.notifications.models import Notification, NotificationDelivery
from fortunex.platform.notifications.permissions import VIEW_DELIVERIES
from fortunex.shared_kernel.api.permissions import requires_permission
from fortunex.shared_kernel.domain.errors import ValidationFailed

TAGS = ["notifications"]


def _choice(request: Request, name: str, allowed: set[str]) -> str | None:
    value = request.query_params.get(name)
    if not value:
        return None
    value = value.upper()
    if value not in allowed:
        raise ValidationFailed(details={name: [f"Must be one of {', '.join(sorted(allowed))}."]})
    return value


@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("unread", OpenApiTypes.BOOL, description="Only unread notifications"),
        OpenApiParameter("category", OpenApiTypes.STR, enum=[c.value for c in Category]),
    ],
)
class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer

    def get_queryset(self) -> QuerySet[Notification]:
        if getattr(self, "swagger_fake_view", False):  # OpenAPI generation has no user
            return Notification.objects.none()
        qs = services.my_notifications()
        if self.request.query_params.get("unread", "").lower() in ("1", "true", "yes"):
            qs = qs.filter(read_at__isnull=True)
        category = _choice(self.request, "category", {c.value for c in Category})
        if category:
            qs = qs.filter(category=category)
        return qs


class SummaryView(APIView):
    @extend_schema(tags=TAGS, responses=SummarySerializer)
    def get(self, request: Request) -> Response:
        return Response(SummarySerializer({"unread": services.unread_count()}).data)


class MarkReadView(APIView):
    @extend_schema(tags=TAGS, request=None, responses=NotificationSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        return Response(NotificationSerializer(services.mark_read(pk)).data)


class MarkAllReadView(APIView):
    @extend_schema(tags=TAGS, request=ReadAllSerializer, responses=ReadAllResultSerializer)
    def post(self, request: Request) -> Response:
        data = ReadAllSerializer(data=request.data or {})
        data.is_valid(raise_exception=True)
        updated = services.mark_all_read(data.validated_data.get("category"))
        return Response(ReadAllResultSerializer({"updated": updated}).data)


class PreferencesView(APIView):
    @extend_schema(tags=TAGS, responses=PreferenceSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(PreferenceSerializer(cast(Any, services.my_preferences()), many=True).data)

    @extend_schema(tags=TAGS, request=PreferenceUpdateSerializer, responses=PreferenceSerializer(many=True))
    def put(self, request: Request) -> Response:
        data = PreferenceUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changes: list[dict[str, Any]] = data.validated_data["preferences"]
        result = services.set_preferences([(c["type_code"], c["email"]) for c in changes])
        return Response(PreferenceSerializer(cast(Any, result), many=True).data, status=status.HTTP_200_OK)


@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("status", OpenApiTypes.STR, enum=[s.value for s in DeliveryStatus]),
        OpenApiParameter("channel", OpenApiTypes.STR, enum=[c.value for c in Channel]),
    ],
)
class DeliveryLogView(generics.ListAPIView):
    serializer_class = DeliverySerializer
    permission_classes = [requires_permission(VIEW_DELIVERIES)]

    def get_queryset(self) -> QuerySet[NotificationDelivery]:
        if getattr(self, "swagger_fake_view", False):
            return NotificationDelivery.objects.none()
        qs = NotificationDelivery.objects.select_related("notification").order_by("-created_at", "-id")
        state = _choice(self.request, "status", {s.value for s in DeliveryStatus})
        if state:
            qs = qs.filter(status=state)
        channel = _choice(self.request, "channel", {c.value for c in Channel})
        if channel:
            qs = qs.filter(channel=channel)
        return qs
