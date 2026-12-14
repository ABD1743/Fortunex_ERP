"""Document API: upload centre, documents and versions, processing queue, signed downloads (guide §5)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.conf import settings
from django.db.models import QuerySet
from django.http import StreamingHttpResponse
from django.urls import reverse
from django.utils.http import content_disposition_header
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import APIException
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle, UserRateThrottle
from rest_framework.views import APIView

from fortunex.platform.documents import intake, services
from fortunex.platform.documents.api.serializers import (
    DocumentDetailSerializer,
    DocumentSerializer,
    DocumentTypeSerializer,
    DocumentUpdateSerializer,
    DownloadLinkSerializer,
    IntakeBatchDetailSerializer,
    IntakeBatchSerializer,
    IntakeItemSerializer,
    JobSerializer,
    NewVersionSerializer,
    RowVersionSerializer,
    TextPreviewSerializer,
    UploadSerializer,
)
from fortunex.platform.documents.domain.rules import DocumentStatus, JobStatus
from fortunex.platform.documents.models import Document, DocumentJob, IntakeBatch
from fortunex.platform.documents.storage.base import get_store
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, ValidationFailed

TAGS = ["documents"]


class UploadThrottle(UserRateThrottle):
    """Uploads are expensive (disk, scan, OCR): a lower rate than the general API."""

    scope = "document_upload"
    rate = "60/min"


def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or not ctx.is_authenticated:
        raise AuthenticationRequired()
    return ctx


def _flag(request: Request, name: str) -> bool:
    return request.query_params.get(name, "").lower() in ("1", "true", "yes")


def _choice(request: Request, name: str, allowed: set[str]) -> str:
    value = request.query_params.get(name, "").upper()
    if value and value not in allowed:
        raise ValidationFailed(details={name: [f"Must be one of {', '.join(sorted(allowed))}."]})
    return value


class RequestTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_code = "upload_too_large"
    default_detail = "The files are too large to upload together. Upload fewer at a time."


def _check_request_size(request: Request) -> None:
    """Refuse an oversized upload from its Content-Length, before any file is written to disk."""
    limit = int(settings.FORTUNEX.get("DOCUMENT_MAX_REQUEST_MB", 250)) * 1024 * 1024
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > limit:
        raise RequestTooLarge()


def _incoming(upload: Any) -> intake.Incoming:
    return intake.Incoming(upload.name or "", upload.file)


# --- types ---------------------------------------------------------------------------------------
class DocumentTypeListView(APIView):
    @extend_schema(tags=TAGS, responses=DocumentTypeSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(DocumentTypeSerializer(services.document_types(), many=True).data)


# --- upload centre -------------------------------------------------------------------------------
@extend_schema(
    tags=TAGS, parameters=[OpenApiParameter("all", OpenApiTypes.BOOL, description="Every user's intake")]
)
class IntakeView(generics.ListAPIView):
    serializer_class = IntakeBatchSerializer
    parser_classes = [MultiPartParser]

    def get_throttles(self) -> list[BaseThrottle]:
        return [UploadThrottle()] if self.request.method == "POST" else super().get_throttles()

    def get_queryset(self) -> QuerySet[IntakeBatch]:
        if getattr(self, "swagger_fake_view", False):
            return IntakeBatch.objects.none()
        return services.batches(everyone=_flag(self.request, "all"))

    @extend_schema(
        tags=TAGS,
        request={"multipart/form-data": UploadSerializer},
        responses={201: IntakeBatchDetailSerializer},
    )
    def post(self, request: Request) -> Response:
        _check_request_size(request)
        data = UploadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        subject = (
            intake.Subject(values["subject_type"], values["subject_id"])
            if values.get("subject_type")
            else None
        )
        batch = intake.receive_upload(
            _ctx(),
            [_incoming(f) for f in values["files"]],
            doc_type=values.get("doc_type") or None,
            subject=subject,
            comment=values.get("comment", ""),
            team=values.get("business_team_id", intake.SuggestedTeam.OWN),
        )
        return Response(_batch_detail(batch), status=status.HTTP_201_CREATED)


def _batch_detail(batch: IntakeBatch) -> dict[str, Any]:
    items = list(services.batch_items(batch))
    readable = services.readable_documents(i.duplicate_of.document_id for i in items if i.duplicate_of)
    return dict(IntakeBatchDetailSerializer(batch, context={"items": items, "readable": readable}).data)


class IntakeDetailView(APIView):
    @extend_schema(tags=TAGS, responses=IntakeBatchDetailSerializer)
    def get(self, request: Request, pk: UUID) -> Response:
        return Response(_batch_detail(services.get_batch(pk)))


# --- documents -----------------------------------------------------------------------------------
@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("doc_type", OpenApiTypes.STR, description="Type code, or NONE for untyped"),
        OpenApiParameter("status", OpenApiTypes.STR, enum=[s.value for s in DocumentStatus]),
        OpenApiParameter(
            "search", OpenApiTypes.STR, description="Title, file name or reference (PO, invoice …)"
        ),
        OpenApiParameter("needs_review", OpenApiTypes.BOOL),
        OpenApiParameter("team", OpenApiTypes.STR, description="Team id, or NONE for no team yet"),
        OpenApiParameter("subject_type", OpenApiTypes.STR),
        OpenApiParameter("subject_id", OpenApiTypes.UUID),
    ],
)
class DocumentListView(generics.ListAPIView):
    serializer_class = DocumentSerializer

    def get_queryset(self) -> QuerySet[Document]:
        if getattr(self, "swagger_fake_view", False):
            return Document.objects.none()
        params = self.request.query_params
        subject_type, subject_id = params.get("subject_type", ""), params.get("subject_id", "")
        if subject_type or subject_id:
            try:
                return services.documents_for(subject_type, UUID(subject_id))
            except ValueError as exc:
                raise ValidationFailed(details={"subject_id": ["Must be a UUID."]}) from exc
        team = params.get("team", "").upper()
        try:
            team = team if team in ("", "NONE") else str(UUID(team))
        except ValueError as exc:
            raise ValidationFailed(details={"team": ["Must be a team id or NONE."]}) from exc
        return services.documents(
            doc_type=params.get("doc_type", "").upper()[:40],
            status=_choice(self.request, "status", {s.value for s in DocumentStatus}),
            search=params.get("search", "")[:100],
            needs_review=_flag(self.request, "needs_review"),
            team=team,
        )


def _document_detail(document: Document) -> dict[str, Any]:
    versions = list(services.versions_of(document))
    others = (v.possible_duplicate_of.document_id for v in versions if v.possible_duplicate_of)
    context = {
        "versions": versions,
        "readable": services.readable_documents(others),
        "allowed_actions": services.allowed_actions(document),
    }
    return dict(DocumentDetailSerializer(document, context=context).data)


class DocumentDetailView(APIView):
    @extend_schema(tags=TAGS, responses=DocumentDetailSerializer)
    def get(self, request: Request, pk: UUID) -> Response:
        return Response(_document_detail(services.get_document(pk)))

    @extend_schema(tags=TAGS, request=DocumentUpdateSerializer, responses=DocumentDetailSerializer)
    def patch(self, request: Request, pk: UUID) -> Response:
        data = DocumentUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        change = services.DocumentChange(
            row_version=values["row_version"],
            title=values.get("title"),
            doc_type=values.get("doc_type"),
            set_team="business_team_id" in values,
            business_team_id=values.get("business_team_id"),
        )
        return Response(_document_detail(services.update_document(pk, change)))


class DocumentArchiveView(APIView):
    @extend_schema(tags=TAGS, request=RowVersionSerializer, responses=DocumentDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        data = RowVersionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(_document_detail(services.archive_document(pk, data.validated_data["row_version"])))


class DocumentNewVersionView(APIView):
    parser_classes = [MultiPartParser]
    throttle_classes = [UploadThrottle]

    @extend_schema(
        tags=TAGS,
        request={"multipart/form-data": NewVersionSerializer},
        responses={201: IntakeItemSerializer},
    )
    def post(self, request: Request, pk: UUID) -> Response:
        _check_request_size(request)
        document = services.get_document(pk)
        data = NewVersionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        item = intake.receive_new_version(
            _ctx(), document, _incoming(data.validated_data["file"]), data.validated_data.get("comment", "")
        )
        duplicate = [item.duplicate_of.document_id] if item.duplicate_of else []
        context = {"readable": services.readable_documents(duplicate)}
        return Response(IntakeItemSerializer(item, context=context).data, status=status.HTTP_201_CREATED)


# --- versions ------------------------------------------------------------------------------------
class DownloadLinkView(APIView):
    @extend_schema(tags=TAGS, request=None, responses=DownloadLinkSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        link = services.download_link(pk)
        url = reverse("v1:document-file", kwargs={"token": link.token})
        return Response(DownloadLinkSerializer({"url": url, "expires_at": link.expires_at}).data)


class VersionTextView(APIView):
    @extend_schema(tags=TAGS, responses=TextPreviewSerializer)
    def get(self, request: Request, pk: UUID) -> Response:
        return Response(TextPreviewSerializer(services.text_preview(pk)).data)


class VersionRetryView(APIView):
    @extend_schema(tags=TAGS, request=None, responses=DocumentDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        version = services.retry(pk)
        return Response(_document_detail(services.get_document(version.document_id)))


# --- processing queue ----------------------------------------------------------------------------
@extend_schema(
    tags=TAGS, parameters=[OpenApiParameter("status", OpenApiTypes.STR, enum=[s.value for s in JobStatus])]
)
class QueueView(generics.ListAPIView):
    serializer_class = JobSerializer

    def get_queryset(self) -> QuerySet[DocumentJob]:
        if getattr(self, "swagger_fake_view", False):
            return DocumentJob.objects.none()
        return services.queue(_choice(self.request, "status", {s.value for s in JobStatus}))


# --- signed file download ------------------------------------------------------------------------
class FileDownloadView(APIView):
    """Serve one file for a signed, 5-minute link (no bearer token: a browser follows it directly).

    The link was issued after the access and malware checks, and names exactly one blob. The
    response can never run as a page of our site: it is an attachment, its type is not sniffed,
    and a sandbox CSP applies even if a browser chose to render it.
    """

    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=TAGS, responses={(200, "application/octet-stream"): OpenApiResponse(OpenApiTypes.BINARY)}
    )
    def get(self, request: Request, token: str) -> StreamingHttpResponse:
        grant = services.redeem_link(token)
        response = StreamingHttpResponse(
            get_store().chunks(grant.storage_key), content_type=grant.content_type
        )
        disposition = content_disposition_header(True, grant.file_name) or "attachment"
        response["Content-Length"] = str(grant.size)
        response["Content-Disposition"] = disposition
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "sandbox; default-src 'none'"
        response["Cache-Control"] = "private, no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response
