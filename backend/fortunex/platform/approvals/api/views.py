"""Approval engine API: inbox, requests and decisions, policies (design §7.8)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from fortunex.platform.approvals import policies, selectors, services
from fortunex.platform.approvals.api.serializers import (
    ApprovalPolicySerializer,
    ApprovalRequestDetailSerializer,
    ApprovalRequestListSerializer,
    DecisionSerializer,
    InboxItemSerializer,
)
from fortunex.platform.approvals.domain.rules import Decision, RequestStatus
from fortunex.platform.approvals.models import ApprovalPolicy, ApprovalRequest, ApprovalStep
from fortunex.platform.approvals.permissions import MANAGE_POLICIES
from fortunex.shared_kernel.api.permissions import requires_permission
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, ValidationFailed

BOXES = ("submitted", "handled", "all")


def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx


def _user_id() -> UUID:
    user_id = _ctx().user_id
    if user_id is None:
        raise AuthenticationRequired()
    return user_id


def _group_id() -> UUID:
    group_id = _ctx().group_id
    if group_id is None:
        raise AuthenticationRequired()
    return group_id


def _uuid_param(request: Request, name: str) -> UUID | None:
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError as exc:
        raise ValidationFailed(details={name: ["Must be a UUID."]}) from exc


@extend_schema(
    tags=["approvals"],
    summary="Steps waiting for my decision",
    parameters=[
        OpenApiParameter("doc_type", OpenApiTypes.STR),
        OpenApiParameter("company_id", OpenApiTypes.UUID),
    ],
)
class InboxView(generics.ListAPIView):
    serializer_class = InboxItemSerializer

    def get_queryset(self) -> QuerySet[ApprovalStep]:
        if getattr(self, "swagger_fake_view", False):  # OpenAPI generation has no user
            return ApprovalStep.objects.none()
        qs = selectors.inbox(_user_id()).prefetch_related("request__steps")
        doc_type = self.request.query_params.get("doc_type")
        if doc_type:
            qs = qs.filter(request__doc_type=doc_type.upper())
        company_id = _uuid_param(self.request, "company_id")
        if company_id:
            qs = qs.filter(request__company_id=company_id)
        return qs


@extend_schema_view(
    list=extend_schema(
        tags=["approvals"],
        parameters=[
            OpenApiParameter("box", OpenApiTypes.STR, enum=BOXES, description="submitted | handled | all"),
            OpenApiParameter("status", OpenApiTypes.STR, enum=[s.value for s in RequestStatus]),
            OpenApiParameter("doc_type", OpenApiTypes.STR),
            OpenApiParameter("company_id", OpenApiTypes.UUID),
            OpenApiParameter("subject_type", OpenApiTypes.STR),
            OpenApiParameter("subject_id", OpenApiTypes.UUID),
        ],
    ),
    retrieve=extend_schema(tags=["approvals"]),
)
class ApprovalRequestViewSet(viewsets.ReadOnlyModelViewSet):
    def get_serializer_class(self) -> type[Any]:
        return ApprovalRequestListSerializer if self.action == "list" else ApprovalRequestDetailSerializer

    def get_serializer_context(self) -> dict[str, Any]:
        context = super().get_serializer_context()
        ctx = current_context()
        context["user_id"] = ctx.user_id if ctx else None
        return context

    def get_queryset(self) -> QuerySet[ApprovalRequest]:
        if getattr(self, "swagger_fake_view", False):  # OpenAPI generation has no user
            return ApprovalRequest.objects.none()
        ctx = _ctx()
        qs = selectors.visible_requests(ctx).select_related("policy")
        if self.action != "list":
            return selectors.with_detail_relations(qs)

        params = self.request.query_params
        box = params.get("box", "all")
        if box not in BOXES:
            raise ValidationFailed(details={"box": [f"One of {', '.join(BOXES)}."]})
        if box == "submitted":
            qs = qs.filter(requested_by_id=_user_id())
        elif box == "handled":
            qs = qs.filter(
                steps__approvers__user_id=_user_id(), steps__approvers__removed_at__isnull=True
            ).distinct()
        status_value = params.get("status")
        if status_value:
            if status_value not in RequestStatus.__members__:
                raise ValidationFailed(details={"status": ["Unknown status."]})
            qs = qs.filter(status=status_value)
        if params.get("doc_type"):
            qs = qs.filter(doc_type=params["doc_type"].upper())
        if params.get("subject_type"):
            qs = qs.filter(subject_type=params["subject_type"])
        for name in ("company_id", "subject_id"):
            value = _uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{name: value})
        return selectors.with_list_relations(qs).order_by("-requested_at")

    def _respond(self, request_id: UUID) -> Response:
        instance = self.get_queryset().get(pk=request_id)
        return Response(self.get_serializer(instance).data)

    def _decide(self, request: Request, decision: Decision) -> Response:
        approval = self.get_object()  # 404 unless visible
        body = DecisionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        services.decide(
            approval.pk,
            decision,
            expected_version=body.validated_data["row_version"],
            comment=body.validated_data["comment"],
        )
        return self._respond(approval.pk)

    @extend_schema(tags=["approvals"], request=DecisionSerializer, responses=ApprovalRequestDetailSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, Decision.APPROVE)

    @extend_schema(tags=["approvals"], request=DecisionSerializer, responses=ApprovalRequestDetailSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, Decision.REJECT)

    @extend_schema(
        tags=["approvals"],
        request=DecisionSerializer,
        responses=ApprovalRequestDetailSerializer,
        summary="Return to the submitter for correction",
    )
    @action(detail=True, methods=["post"], url_path="return")
    def return_(self, request: Request, pk: str | None = None) -> Response:
        return self._decide(request, Decision.RETURN)

    @extend_schema(tags=["approvals"], request=DecisionSerializer, responses=ApprovalRequestDetailSerializer)
    @action(detail=True, methods=["post"])
    def withdraw(self, request: Request, pk: str | None = None) -> Response:
        approval = self.get_object()
        body = DecisionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        services.withdraw(
            approval.pk,
            expected_version=body.validated_data["row_version"],
            comment=body.validated_data["comment"],
        )
        return self._respond(approval.pk)


@extend_schema_view(
    list=extend_schema(tags=["approvals"]),
    retrieve=extend_schema(tags=["approvals"]),
    create=extend_schema(tags=["approvals"]),
    update=extend_schema(tags=["approvals"]),
)
class ApprovalPolicyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Everyone may read the policies; changing them needs ``approvals.manage_policies``.

    Policies are never deleted (running requests refer to them): set ``is_active`` to false.
    """

    serializer_class = ApprovalPolicySerializer
    permission_classes = [requires_permission(MANAGE_POLICIES, safe_methods_open=True)]
    http_method_names = ["get", "post", "put", "head", "options"]

    def get_queryset(self) -> QuerySet[ApprovalPolicy]:
        qs = ApprovalPolicy.objects.prefetch_related("steps").order_by("doc_type", "-priority", "code")
        doc_type = self.request.query_params.get("doc_type")
        if doc_type:
            qs = qs.filter(doc_type=doc_type.upper())
        return qs

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        group_id = _group_id()
        serializer = ApprovalPolicySerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        policy = policies.create_policy(group_id, serializer.to_spec())
        return Response(self.get_serializer(self._fresh(policy.pk)).data, status=status.HTTP_201_CREATED)

    def update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        policy = self.get_object()
        serializer = ApprovalPolicySerializer(
            policy, data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        version = serializer.validated_data.get("row_version")
        if version is None:
            raise ValidationFailed(details={"row_version": ["Send the version you edited."]})
        policies.update_policy(policy, serializer.to_spec(), expected_version=version)
        return Response(self.get_serializer(self._fresh(policy.pk)).data)

    def _fresh(self, pk: UUID) -> ApprovalPolicy:
        return self.get_queryset().get(pk=pk)
