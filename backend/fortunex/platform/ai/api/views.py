"""AI Platform Core API (guide docs/modules/ai-platform-core.md §5). Reads are open to signed-in
users of the company; reviewing, running and managing automation need their permissions."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import Count, QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.docintel.schemas import SCHEMA_FOR_TYPE
from fortunex.platform.ai import gateway, policies, review, worker
from fortunex.platform.ai.api import serializers as s
from fortunex.platform.ai.domain.rules import DEFAULT_AMBER, DEFAULT_GREEN, AutonomyLevel, Band, RunStatus
from fortunex.platform.ai.models import AutomationPolicy, Draft, ExtractionRun
from fortunex.platform.ai.targets import target_for
from fortunex.shared_kernel.api.permissions import requires_permission
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, ValidationFailed

TAGS = ["ai"]
REVIEW_DRAFTS = "ai.review_drafts"
RUN_EXTRACTION = "ai.run_extraction"
MANAGE_AUTOMATION = "ai.manage_automation"


def _valid(serializer_class: type[Any], request: Request) -> dict[str, Any]:
    data = serializer_class(data=request.data)
    data.is_valid(raise_exception=True)
    return dict(data.validated_data)


def _company() -> UUID:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    if ctx.active_company_id is None:
        raise ValidationFailed(details={"company": ["Choose the company you are working in."]})
    return ctx.active_company_id


def _detail(draft: Draft, code: int = status.HTTP_200_OK) -> Response:
    thresholds = policies.thresholds(draft.company_id, draft.doc_type)
    rows = review.fields_of(draft)
    return Response(s.DraftDetailSerializer(draft, field_rows=rows, thresholds=thresholds).data, status=code)


class AiStatusView(APIView):
    @extend_schema(tags=TAGS, responses=s.AiStatusSerializer)
    def get(self, request: Request) -> Response:
        st = gateway.status(_company())
        return Response(
            s.AiStatusSerializer(
                {
                    "provider": st.provider,
                    "model": st.model,
                    "enabled": st.enabled,
                    "available": st.available,
                    "budget_usd": st.budget_usd,
                    "spent_usd": st.spent_usd,
                }
            ).data
        )


@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("status", OpenApiTypes.STR, description="Comma-separated run statuses"),
        OpenApiParameter("version", OpenApiTypes.UUID),
        OpenApiParameter("document", OpenApiTypes.UUID),
    ],
)
class RunListView(generics.ListAPIView):
    serializer_class = s.ExtractionRunSerializer

    def get_queryset(self) -> QuerySet[ExtractionRun]:
        rows = ExtractionRun.objects.filter(company_id=_company())
        wanted = [v for v in self.request.query_params.get("status", "").upper().split(",") if v]
        if wanted:
            rows = rows.filter(status__in=[v for v in wanted if v in RunStatus.__members__])
        for name, column in (("version", "version_id"), ("document", "document_id")):
            value = self.request.query_params.get(name)
            if value:
                try:
                    rows = rows.filter(**{column: UUID(value)})
                except ValueError as exc:
                    raise ValidationFailed(details={name: ["Not a valid id."]}) from exc
        return (
            rows.select_related("document", "version")
            .annotate(draft_count=Count("drafts"))
            .order_by("-created_at")
        )


class VersionExtractView(APIView):
    permission_classes = [requires_permission(RUN_EXTRACTION)]

    @extend_schema(tags=TAGS, request=None, responses={202: s.ExtractionRunSerializer})
    def post(self, request: Request, pk: UUID) -> Response:
        run = worker.request_run(pk)
        row = (
            ExtractionRun.objects.select_related("document", "version")
            .annotate(draft_count=Count("drafts"))
            .get(pk=run.pk)
        )
        return Response(s.ExtractionRunSerializer(row).data, status=status.HTTP_202_ACCEPTED)


@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("status", OpenApiTypes.STR, description="Comma-separated draft statuses"),
        OpenApiParameter("doc_type", OpenApiTypes.STR),
        OpenApiParameter("band", OpenApiTypes.STR, enum=[b.value for b in Band]),
        OpenApiParameter("document", OpenApiTypes.UUID),
        OpenApiParameter("q", OpenApiTypes.STR, description="PO number or title contains"),
    ],
)
class DraftListView(generics.ListAPIView):
    serializer_class = s.DraftListSerializer

    def get_queryset(self) -> QuerySet[Draft]:
        p = self.request.query_params
        band = p.get("band", "").upper()
        if band and band not in Band.__members__:
            raise ValidationFailed(details={"band": ["Must be GREEN, AMBER or RED."]})
        document = p.get("document")
        try:
            document_id = UUID(document) if document else None
        except ValueError as exc:
            raise ValidationFailed(details={"document": ["Not a valid id."]}) from exc
        return review.drafts(
            status=p.get("status", "").upper(),
            doc_type=p.get("doc_type", "").upper(),
            band=band,
            q=p.get("q", ""),
            document_id=document_id,
        )


class DraftDetailView(APIView):
    permission_classes = [requires_permission(REVIEW_DRAFTS, safe_methods_open=True)]

    @extend_schema(tags=TAGS, responses=s.DraftDetailSerializer)
    def get(self, request: Request, pk: UUID) -> Response:
        return _detail(review.get_draft(pk))

    @extend_schema(tags=TAGS, request=s.DraftCorrectionSerializer, responses=s.DraftDetailSerializer)
    def patch(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.DraftCorrectionSerializer, request)
        changes = [review.Change(c["op"], c.get("path", ""), c.get("value")) for c in v["changes"]]
        return _detail(review.correct(pk, v["row_version"], changes))


class DraftSubmitView(APIView):
    permission_classes = [requires_permission(REVIEW_DRAFTS)]

    @extend_schema(tags=TAGS, request=s.AiRowVersionSerializer, responses=s.DraftDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.AiRowVersionSerializer, request)
        return _detail(review.submit(pk, v["row_version"]))


class DraftRecheckView(APIView):
    permission_classes = [requires_permission(REVIEW_DRAFTS)]

    @extend_schema(tags=TAGS, request=s.AiRowVersionSerializer, responses=s.DraftDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.AiRowVersionSerializer, request)
        return _detail(review.recheck(pk, v["row_version"]))


class DraftRejectView(APIView):
    permission_classes = [requires_permission(REVIEW_DRAFTS)]

    @extend_schema(tags=TAGS, request=s.DraftRejectSerializer, responses=s.DraftDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.DraftRejectSerializer, request)
        return _detail(review.reject(pk, v["row_version"], v["reason"]))


class CompanySettingView(APIView):
    permission_classes = [requires_permission(MANAGE_AUTOMATION, safe_methods_open=True)]

    @extend_schema(tags=TAGS, responses=s.CompanySettingSerializer)
    def get(self, request: Request) -> Response:
        return Response(s.CompanySettingSerializer(policies.company_setting()).data)

    @extend_schema(tags=TAGS, request=s.CompanySettingUpdateSerializer, responses=s.CompanySettingSerializer)
    def put(self, request: Request) -> Response:
        v = _valid(s.CompanySettingUpdateSerializer, request)
        row = policies.update_company_setting(
            row_version=v.get("row_version"),
            ai_enabled=v["ai_enabled"],
            monthly_budget_usd=v.get("monthly_budget_usd"),
        )
        return Response(s.CompanySettingSerializer(row).data)


def _policy_rows() -> list[AutomationPolicy]:
    """Every extractable type, with the company's policy or the default (L2, 90/60)."""
    company_id = _company()
    stored = {p.doc_type: p for p in policies.policy_rows()}
    rows = []
    for doc_type in sorted(set(SCHEMA_FOR_TYPE) | set(stored)):
        row = stored.get(doc_type) or AutomationPolicy(
            company_id=company_id,
            doc_type=doc_type,
            level=AutonomyLevel.L2,
            green_threshold=DEFAULT_GREEN,
            amber_threshold=DEFAULT_AMBER,
        )
        row.has_extractor = doc_type in SCHEMA_FOR_TYPE  # type: ignore[attr-defined]
        row.has_target = target_for(doc_type) is not None  # type: ignore[attr-defined]
        rows.append(row)
    return rows


class PolicyListView(APIView):
    @extend_schema(tags=TAGS, responses=s.AutomationPolicySerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(s.AutomationPolicySerializer(_policy_rows(), many=True).data)


class PolicyDetailView(APIView):
    permission_classes = [requires_permission(MANAGE_AUTOMATION)]

    @extend_schema(
        tags=TAGS, request=s.AutomationPolicyUpdateSerializer, responses=s.AutomationPolicySerializer
    )
    def put(self, request: Request, doc_type: str) -> Response:
        v = _valid(s.AutomationPolicyUpdateSerializer, request)
        policies.set_policy(
            doc_type=doc_type.upper(),
            level=v["level"],
            green=v["green_threshold"],
            amber=v["amber_threshold"],
            note=v.get("note", ""),
        )
        row = next(r for r in _policy_rows() if r.doc_type == doc_type.upper())
        return Response(s.AutomationPolicySerializer(row).data)
