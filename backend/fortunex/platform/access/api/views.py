"""Access API: the list of teams and stand-ins for approvers. Administration follows in step 4."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.platform.access import delegations
from fortunex.platform.access.api.serializers import (
    BusinessTeamSerializer,
    DelegationOptionsSerializer,
    DelegationSerializer,
    EndDelegationSerializer,
    NewDelegationSerializer,
)
from fortunex.platform.access.domain.rules import MAX_DELEGATION_DAYS
from fortunex.platform.access.models import BusinessTeam, Delegation
from fortunex.shared_kernel.application.authorization import record_scope
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.application.permissions import declared_permissions
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, ValidationFailed


def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None or ctx.group_id is None:
        raise AuthenticationRequired()
    return ctx


def _uuid(request: Request, name: str) -> UUID | None:
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError as exc:
        raise ValidationFailed(details={name: ["Must be a UUID."]}) from exc


class TeamListView(APIView):
    """The active teams by name, to choose from. Names only: not who is in them."""

    @extend_schema(
        tags=["access"],
        parameters=[
            OpenApiParameter(
                "for",
                str,
                description="Permission codes, comma separated: only the teams for which the person holds "
                "one of them in the active company",
            )
        ],
        responses=BusinessTeamSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        ctx = _ctx()
        teams = list(BusinessTeam.objects.filter(group_id=ctx.group_id, is_active=True).order_by("name"))
        if "for" in request.query_params:
            codes = {c for c in request.query_params["for"].split(",") if c}
            if not codes or codes - set(declared_permissions()):
                raise ValidationFailed(details={"for": ["Unknown permission."]})
            company = ctx.active_company_id
            scopes = [record_scope(ctx, c, company_id=company) for c in codes] if company else []
            teams = [t for t in teams if any(s.covers_team(t.pk) for s in scopes)]
        return Response(BusinessTeamSerializer(teams, many=True).data)


class _DelegationView(generics.GenericAPIView):
    serializer_class = DelegationSerializer

    def get_serializer_context(self) -> dict[str, Any]:
        context = super().get_serializer_context()
        ctx = current_context()
        context["user_id"] = ctx.user_id if ctx else None
        context["may_manage"] = delegations.may_manage(ctx) if ctx else False
        return context


class DelegationListView(_DelegationView, generics.ListAPIView):
    """Stand-ins that concern me; all of them with ``access.manage_delegations``."""

    def get_queryset(self) -> QuerySet[Delegation]:
        if getattr(self, "swagger_fake_view", False):  # OpenAPI generation has no user
            return Delegation.objects.none()
        rows = delegations.visible_delegations(_ctx())
        if self.request.query_params.get("open") == "true":
            rows = rows.filter(Q(ends_on__gte=timezone.localdate()), revoked_at__isnull=True)
        return rows

    @extend_schema(
        tags=["access"],
        summary="Who stands in for whom",
        parameters=[OpenApiParameter("open", OpenApiTypes.BOOL, description="Only current and planned ones")],
    )
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["access"],
        summary="Let someone decide my approvals while I am away",
        request=NewDelegationSerializer,
        responses={201: DelegationSerializer},
    )
    def post(self, request: Request) -> Response:
        body = NewDelegationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        row = delegations.create_delegation(
            delegations.NewDelegation(role_code=data.pop("role") or None, **data)
        )
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)


class EndDelegationView(_DelegationView):
    @extend_schema(
        tags=["access"],
        summary="End a stand-in now",
        request=EndDelegationSerializer,
        responses=DelegationSerializer,
    )
    def post(self, request: Request, pk: UUID) -> Response:
        body = EndDelegationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = delegations.end_delegation(
            pk, reason=body.validated_data["reason"], expected_version=body.validated_data["row_version"]
        )
        return Response(self.get_serializer(row).data)


class DelegationOptionsView(APIView):
    @extend_schema(
        tags=["access"],
        summary="What can be handed over, and to whom",
        parameters=[
            OpenApiParameter("delegator_id", OpenApiTypes.UUID, description="Left out: myself"),
            OpenApiParameter("role", OpenApiTypes.STR),
            OpenApiParameter("company_id", OpenApiTypes.UUID),
        ],
        responses=DelegationOptionsSerializer,
    )
    def get(self, request: Request) -> Response:
        ctx = _ctx()
        found = delegations.options(
            _uuid(request, "delegator_id"),
            request.query_params.get("role") or None,
            _uuid(request, "company_id"),
        )
        return Response(
            DelegationOptionsSerializer(
                {
                    "max_days": MAX_DELEGATION_DAYS,
                    "can_manage": delegations.may_manage(ctx),
                    "approvers": delegations.approvers_to_choose(ctx),
                    "roles": found.roles,
                    "companies": found.companies,
                    "people": found.people,
                }
            ).data
        )
