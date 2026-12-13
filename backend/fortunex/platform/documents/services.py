"""Document services for people: find, review, re-type, archive, download (guide §4–§5).

Reads go through row-level security, so a user only ever sees documents of companies they may
access. Downloads and text are only served for files scanned CLEAN.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from django.core import signing
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.documents.domain.rules import (
    MAX_NAME,
    DocumentStatus,
    ScanStatus,
    TypeSource,
    VersionStatus,
    clean_name,
)
from fortunex.platform.documents.events import DocumentTypeConfirmed
from fortunex.platform.documents.models import (
    Document,
    DocumentJob,
    DocumentType,
    DocumentVersion,
    IntakeBatch,
)
from fortunex.platform.documents.permissions import MANAGE
from fortunex.platform.documents.pipeline import load_text, retry_version
from fortunex.shared_kernel.application import authorization
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.application.events import publish
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    AuthenticationRequired,
    ConcurrencyConflict,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)

LINK_SALT = "fortunex.documents.download"
LINK_TTL = timedelta(minutes=5)
MAX_TEXT_PREVIEW = 200_000


def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx


def _scope[M: (Document, DocumentVersion, IntakeBatch, DocumentJob)](model: type[M]) -> QuerySet[M]:
    """Rows of the companies the user may access. Row-level security enforces the same in the
    database; filtering here too keeps the service correct under any database role."""
    return model.objects.filter(company_id__in=_ctx().company_ids)


def can_manage(ctx: RequestContext) -> bool:
    return authorization.get_permission_checker().has_permission(
        ctx, MANAGE, company_id=ctx.active_company_id
    )


# --- types -----------------------------------------------------------------------------------------
def document_types() -> QuerySet[DocumentType]:
    return DocumentType.objects.filter(is_active=True).order_by("sort_order", "name")


# --- documents -------------------------------------------------------------------------------------
def documents(
    *, doc_type: str = "", status: str = "", search: str = "", needs_review: bool = False
) -> QuerySet[Document]:
    """Documents of the active company (all visible companies when none is active)."""
    ctx = _ctx()
    rows = _scope(Document).select_related("doc_type", "current_version", "current_version__file")
    if ctx.active_company_id is not None:
        rows = rows.filter(company_id=ctx.active_company_id)
    rows = rows.filter(status=status or DocumentStatus.ACTIVE)
    if doc_type == "NONE":
        rows = rows.filter(doc_type__isnull=True)
    elif doc_type:
        rows = rows.filter(doc_type__code=doc_type)
    if needs_review:
        rows = rows.filter(current_version__status=VersionStatus.NEEDS_REVIEW)
    text = search.strip()
    if text:
        rows = rows.filter(
            Q(title__icontains=text)
            | Q(current_version__original_name__icontains=text)
            | Q(references__has_any_keys=_reference_guesses(text))
        )
    return rows.order_by("-created_at", "-id")


def _reference_guesses(text: str) -> list[str]:
    value = text.upper().strip()
    return (
        [f"{kind}:{value}" for kind in ("PO", "INVOICE", "STYLE", "CONTAINER", "LC", "BL")] if value else []
    )


def documents_for(subject_type: str, subject_id: UUID) -> QuerySet[Document]:
    return (
        _scope(Document)
        .filter(subject_type=subject_type, subject_id=subject_id, status=DocumentStatus.ACTIVE)
        .select_related("doc_type", "current_version")
        .order_by("-created_at")
    )


def get_document(document_id: UUID) -> Document:
    _ctx()
    document = _scope(Document).select_related("doc_type", "current_version").filter(pk=document_id).first()
    if document is None:
        raise NotFound()
    return document


def versions_of(document: Document) -> QuerySet[DocumentVersion]:
    return document.versions.select_related("file", "possible_duplicate_of__document").order_by("-version_no")


@dataclass(frozen=True, slots=True)
class DocumentChange:
    row_version: int
    title: str | None = None
    doc_type: str | None = None  # code; confirming the current type marks the review done


def update_document(document_id: UUID, change: DocumentChange) -> Document:
    ctx = _ctx()
    with transaction.atomic():
        document = _scope(Document).select_for_update().filter(pk=document_id).first()
        if document is None:
            raise NotFound()
        if document.row_version != change.row_version:
            raise ConcurrencyConflict()
        if document.status != DocumentStatus.ACTIVE:
            raise InvalidStateTransition("Archived documents cannot be changed.")
        fields: list[str] = []
        if change.title is not None:
            title = clean_name(change.title.strip()) if change.title.strip() else ""
            if not title:
                raise ValidationFailed(details={"title": ["Enter a title."]})
            document.title = title[:MAX_NAME]
            fields.append("title")
        if change.doc_type is not None:
            new_type = DocumentType.objects.filter(code=change.doc_type, is_active=True).first()
            if new_type is None:
                raise ValidationFailed(
                    details={"doc_type": [f"'{change.doc_type}' is not an active document type."]}
                )
            document.doc_type, document.type_source = new_type, TypeSource.USER
            document.type_confidence = Decimal("100.00")
            fields += ["doc_type", "type_source", "type_confidence"]
            if document.ai_generated:
                document.ai_reviewed_by_id, document.ai_reviewed_at = ctx.user_id, timezone.now()
                fields += ["ai_reviewed_by", "ai_reviewed_at"]
            current = document.current_version
            if current is not None and current.status == VersionStatus.NEEDS_REVIEW:
                current.status = VersionStatus.READY
                current.status_reason = f"Type confirmed as {new_type.name}."
                current.save(update_fields=["status", "status_reason"])
        if fields:
            document.save(update_fields=fields)
        if change.doc_type is not None and document.current_version_id is not None:
            publish(
                DocumentTypeConfirmed(
                    company_id=document.company_id,
                    document_id=document.pk,
                    version_id=document.current_version_id,
                    doc_type=document.doc_type.code if document.doc_type else "",
                )
            )
    return get_document(document_id)


def apply_ai_type(document_id: UUID, code: str, confidence: Decimal) -> bool:
    """Record the AI classifier's type on a document that has none (AI-native §4.2).

    The ``[AI]`` columns mark it as AI-decided and unreviewed; a person confirming or changing the
    type later sets the reviewer. Returns False when the document already has a type (a person or
    the rules decided first) or the type is not an active type of the group."""
    with transaction.atomic():
        document = Document.objects.select_for_update().filter(pk=document_id).first()
        if document is None or document.doc_type_id is not None or document.status != DocumentStatus.ACTIVE:
            return False
        doc_type = DocumentType.objects.filter(
            group_id=document.company.group_id, code=code, is_active=True
        ).first()
        if doc_type is None:
            return False
        document.doc_type, document.type_source, document.type_confidence = (
            doc_type,
            TypeSource.AI,
            confidence,
        )
        document.ai_generated, document.ai_confidence = True, confidence
        document.save(
            update_fields=["doc_type", "type_source", "type_confidence", "ai_generated", "ai_confidence"]
        )
    return True


def archive_document(document_id: UUID, row_version: int) -> Document:
    _ctx()
    with transaction.atomic():
        document = _scope(Document).select_for_update().filter(pk=document_id).first()
        if document is None:
            raise NotFound()
        if document.row_version != row_version:
            raise ConcurrencyConflict()
        if document.status == DocumentStatus.ARCHIVED:
            raise InvalidStateTransition("The document is already archived.")
        document.status = DocumentStatus.ARCHIVED
        document.save(update_fields=["status"])
    return get_document(document_id)


# --- versions: download, text, retry ---------------------------------------------------------------
def get_version(version_id: UUID) -> DocumentVersion:
    _ctx()
    version = _scope(DocumentVersion).select_related("file", "document").filter(pk=version_id).first()
    if version is None:
        raise NotFound()
    return version


def _require_clean(version: DocumentVersion) -> None:
    if version.file.scan_status != ScanStatus.CLEAN:
        if version.file.scan_status == ScanStatus.INFECTED:
            raise AccessDenied("This file contains malware and cannot be opened.")
        raise InvalidStateTransition("The file has not been scanned yet. Try again in a minute.")


@dataclass(frozen=True, slots=True)
class DownloadLink:
    token: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class DownloadGrant:
    """What a valid link allows: one blob, served under one name and type."""

    storage_key: str
    file_name: str
    content_type: str
    size: int


def download_link(version_id: UUID) -> DownloadLink:
    version = get_version(version_id)
    _require_clean(version)
    payload = {
        "v": str(version.pk),
        "k": version.file.storage_key,
        "n": version.original_name,
        "t": version.file.content_type,
        "s": version.size_bytes,
    }
    return DownloadLink(signing.dumps(payload, salt=LINK_SALT, compress=True), timezone.now() + LINK_TTL)


def redeem_link(token: str) -> DownloadGrant:
    """Validate a signed link. No database access: the link itself carries what was checked."""
    try:
        data = signing.loads(token, salt=LINK_SALT, max_age=LINK_TTL)
    except signing.SignatureExpired as exc:
        raise AccessDenied("The download link has expired. Open the document again.") from exc
    except signing.BadSignature as exc:
        raise NotFound() from exc
    return DownloadGrant(data["k"], data["n"], data["t"], int(data["s"]))


@dataclass(frozen=True, slots=True)
class TextPreview:
    pages: list[dict[str, object]]
    sheets: list[dict[str, object]]
    notes: list[str]
    truncated: bool


def text_preview(version_id: UUID) -> TextPreview:
    version = get_version(version_id)
    _require_clean(version)
    result = load_text(version.file)
    if result is None:
        return TextPreview([], [], list(version.file.read_notes or []), False)
    budget, truncated = MAX_TEXT_PREVIEW, False
    pages: list[dict[str, object]] = []
    for page in result.pages:
        text = page.text[:budget]
        truncated |= len(text) < len(page.text)
        budget -= len(text)
        pages.append({"no": page.no, "method": page.source.upper(), "text": text})
        if budget <= 0:
            truncated = True
            break
    sheets = [{"name": s.name, "rows": s.rows[:200], "row_count": len(s.rows)} for s in result.sheets[:10]]
    return TextPreview(pages, sheets, result.notes, truncated or len(result.sheets) > 10)


def retry(version_id: UUID) -> DocumentVersion:
    ctx = _ctx()
    with transaction.atomic():
        version = (
            _scope(DocumentVersion)
            .select_for_update()
            .select_related("document")
            .filter(pk=version_id)
            .first()
        )
        if version is None:
            raise NotFound()
        if version.created_by_id != ctx.user_id and not can_manage(ctx):
            raise AccessDenied()
        retry_version(version)
    return get_version(version_id)


# --- intake history and queue ----------------------------------------------------------------------
def batches(*, everyone: bool = False) -> QuerySet[IntakeBatch]:
    ctx = _ctx()
    rows = _scope(IntakeBatch)
    if ctx.active_company_id is not None:
        rows = rows.filter(company_id=ctx.active_company_id)
    if everyone:
        if not can_manage(ctx):
            raise AccessDenied()
    else:
        rows = rows.filter(created_by_id=ctx.user_id)
    return rows.order_by("-received_at", "-id")


def get_batch(batch_id: UUID) -> IntakeBatch:
    ctx = _ctx()
    batch = _scope(IntakeBatch).filter(pk=batch_id).first()
    if batch is None or (batch.created_by_id != ctx.user_id and not can_manage(ctx)):
        raise NotFound()
    return batch


def batch_items(batch: IntakeBatch):
    return batch.items.select_related(
        "version", "version__document", "duplicate_of", "duplicate_of__document"
    ).order_by("created_at", "id")


def queue(status: str = "") -> QuerySet[DocumentJob]:
    ctx = _ctx()
    if not can_manage(ctx):
        raise AccessDenied()
    rows = _scope(DocumentJob).select_related("version", "version__document")
    if ctx.active_company_id is not None:
        rows = rows.filter(company_id=ctx.active_company_id)
    if status:
        rows = rows.filter(status=status)
    return rows.order_by("-created_at", "-id")
