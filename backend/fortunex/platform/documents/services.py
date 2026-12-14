"""Document services for people: find, review, re-type, archive, download (guide §4–§5).

Reads go through row-level security, so a user only ever sees documents of companies they may
access, and through ``visibility``, so only those of their teams and customers. A change is checked
in the document's own company. Downloads and text are only served for files scanned CLEAN.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from django.core import signing
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.platform.documents import visibility
from fortunex.platform.documents.domain.rules import (
    MAX_NAME,
    DocumentStatus,
    ScanStatus,
    TypeSource,
    VersionStatus,
    clean_name,
)
from fortunex.platform.documents.events import DocumentTeamChanged, DocumentTypeConfirmed
from fortunex.platform.documents.models import (
    Document,
    DocumentJob,
    DocumentType,
    DocumentVersion,
    IntakeBatch,
    IntakeItem,
)
from fortunex.platform.documents.permissions import MANAGE
from fortunex.platform.documents.pipeline import load_text, retry_version
from fortunex.platform.documents.subjects import can_view_subject
from fortunex.shared_kernel.application.authorization import has_permission, record_scope
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.application.events import publish
from fortunex.shared_kernel.application.teams import team_directory
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    AuthenticationRequired,
    ConcurrencyConflict,
    InvalidStateTransition,
    NotFound,
    ValidationFailed,
)
from fortunex.shared_kernel.infrastructure.scoping import scoped

LINK_SALT = "fortunex.documents.download"
LINK_TTL = timedelta(minutes=5)
MAX_TEXT_PREVIEW = 200_000


def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx


def _require_manage(ctx: RequestContext) -> None:
    if not has_permission(ctx, MANAGE, company_id=ctx.active_company_id):
        raise AccessDenied()


def _locked(document_id: UUID) -> Document:
    """The document, locked, for a person who may see it; "not found" for everyone else."""
    document = Document.objects.select_for_update().filter(pk=document_id).first()
    if document is None or not visibility.can_see(_ctx(), document):
        raise NotFound()
    return document


# --- types -----------------------------------------------------------------------------------------
def document_types() -> QuerySet[DocumentType]:
    return DocumentType.objects.filter(is_active=True).order_by("sort_order", "name")


# --- documents -------------------------------------------------------------------------------------
def documents(
    *, doc_type: str = "", status: str = "", search: str = "", needs_review: bool = False, team: str = ""
) -> QuerySet[Document]:
    """The documents the person may see in the active company (in all companies when none is
    active). ``team`` is a team id, or NONE for documents that have no team yet."""
    ctx = _ctx()
    rows = visibility.visible_documents(ctx).select_related(
        "doc_type", "business_team", "current_version", "current_version__file"
    )
    if ctx.active_company_id is not None:
        rows = rows.filter(company_id=ctx.active_company_id)
    rows = rows.filter(status=status or DocumentStatus.ACTIVE)
    if doc_type == "NONE":
        rows = rows.filter(doc_type__isnull=True)
    elif doc_type:
        rows = rows.filter(doc_type__code=doc_type)
    if team == "NONE":
        rows = rows.filter(business_team__isnull=True)
    elif team:
        rows = rows.filter(business_team_id=UUID(team))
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
    """The documents of a record: all of them for a person who may see the record, otherwise only
    those they may see anyway."""
    ctx = _ctx()
    rows = visibility.visible_documents(ctx)
    if can_view_subject(subject_type, subject_id):
        rows = Document.objects.filter(company_id__in=ctx.company_ids)
    return (
        rows.filter(subject_type=subject_type, subject_id=subject_id, status=DocumentStatus.ACTIVE)
        .select_related("doc_type", "business_team", "current_version", "current_version__file")
        .order_by("-created_at")
    )


def _load(document_id: UUID) -> Document | None:
    return (
        Document.objects.select_related("doc_type", "business_team", "current_version")
        .filter(pk=document_id)
        .first()
    )


def get_document(document_id: UUID) -> Document:
    document = _load(document_id)
    if document is None or not visibility.can_see(_ctx(), document):
        raise NotFound()
    return document


def allowed_actions(document: Document) -> list[str]:
    """What the person may do with the document now; the server checks again on every change."""
    ctx = _ctx()
    if document.status != DocumentStatus.ACTIVE:
        return []
    if visibility.can_change(ctx, document):
        return ["change", "set_team"]
    return ["set_team"] if visibility.can_claim(ctx, document) else []


def versions_of(document: Document) -> QuerySet[DocumentVersion]:
    return document.versions.select_related("file", "possible_duplicate_of__document").order_by("-version_no")


@dataclass(frozen=True, slots=True)
class DocumentChange:
    row_version: int
    title: str | None = None
    doc_type: str | None = None  # code; confirming the current type marks the review done
    set_team: bool = False
    business_team_id: UUID | None = None  # with ``set_team``; None takes the team away


def _set_team(ctx: RequestContext, document: Document, team_id: UUID | None) -> DocumentTeamChanged | None:
    """Moving a document needs the right to work for the old team (checked before) and the new."""
    old = document.business_team_id
    if team_id == old:
        return None
    company_id = document.company_id
    if team_id is None:
        if not visibility.works_for_everyone(ctx, company_id):
            raise AccessDenied("Give the document to another team, or ask a Commercial Head.")
    elif ctx.group_id is None or team_directory().find(team_id, group_id=ctx.group_id) is None:
        raise ValidationFailed(details={"business_team_id": ["Choose an active team."]})
    elif not visibility.may_give_to(ctx, company_id, team_id):
        raise AccessDenied("You can only give documents to a team you work for.")
    document.business_team_id = team_id
    return DocumentTeamChanged(
        company_id=company_id, document_id=document.pk, old_team_id=old, new_team_id=team_id
    )


def update_document(document_id: UUID, change: DocumentChange) -> Document:
    ctx = _ctx()
    with transaction.atomic():
        document = _locked(document_id)
        if not visibility.can_change(ctx, document):
            only_team = change.title is None and change.doc_type is None and change.set_team
            if not (only_team and visibility.can_claim(ctx, document)):
                raise AccessDenied()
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
        moved = _set_team(ctx, document, change.business_team_id) if change.set_team else None
        if moved is not None:
            fields.append("business_team")
        if fields:
            document.save(update_fields=fields)
        if moved is not None:
            publish(moved)
        if change.doc_type is not None and document.current_version_id is not None:
            publish(
                DocumentTypeConfirmed(
                    company_id=document.company_id,
                    document_id=document.pk,
                    version_id=document.current_version_id,
                    doc_type=document.doc_type.code if document.doc_type else "",
                )
            )
    # Not judged again: who gives a document to another team may no longer see it afterwards.
    changed = _load(document_id)
    if changed is None:
        raise NotFound()
    return changed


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
    ctx = _ctx()
    with transaction.atomic():
        document = _locked(document_id)
        if not visibility.can_change(ctx, document):
            raise AccessDenied()
        if document.row_version != row_version:
            raise ConcurrencyConflict()
        if document.status == DocumentStatus.ARCHIVED:
            raise InvalidStateTransition("The document is already archived.")
        document.status = DocumentStatus.ARCHIVED
        document.save(update_fields=["status"])
    return get_document(document_id)


# --- versions: download, text, retry ---------------------------------------------------------------
def get_version(version_id: UUID) -> DocumentVersion:
    ctx = _ctx()
    version = DocumentVersion.objects.select_related("file", "document").filter(pk=version_id).first()
    if version is None or not visibility.can_see(ctx, version.document):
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
            DocumentVersion.objects.select_for_update()
            .select_related("document")
            .filter(pk=version_id)
            .first()
        )
        if version is None or not visibility.can_see(ctx, version.document):
            raise NotFound()
        if version.created_by_id != ctx.user_id and not visibility.can_manage(ctx, version.document):
            raise AccessDenied()
        retry_version(version)
    return get_version(version_id)


# --- intake history and queue ----------------------------------------------------------------------
def _managed(ctx: RequestContext) -> Q:
    """Batches of other people: every one for a person who manages all documents of the company,
    and for a team those that brought a document of the team."""
    everything = [c for c in ctx.company_ids if record_scope(ctx, MANAGE, company_id=c).everything]
    ours = scoped(Document.objects.all(), MANAGE, ctx)
    brought = IntakeItem.objects.filter(version__document__in=ours).values("batch_id")
    return Q(company_id__in=everything) | Q(pk__in=brought)


def batches(*, everyone: bool = False) -> QuerySet[IntakeBatch]:
    ctx = _ctx()
    rows = IntakeBatch.objects.filter(company_id__in=ctx.company_ids)
    if ctx.active_company_id is not None:
        rows = rows.filter(company_id=ctx.active_company_id)
    mine = Q(created_by_id=ctx.user_id)
    if everyone:
        _require_manage(ctx)
        rows = rows.filter(mine | _managed(ctx))
    else:
        rows = rows.filter(mine)
    return rows.order_by("-received_at", "-id")


def get_batch(batch_id: UUID) -> IntakeBatch:
    ctx = _ctx()
    batch = (
        IntakeBatch.objects.filter(
            Q(created_by_id=ctx.user_id) | _managed(ctx), company_id__in=ctx.company_ids
        )
        .filter(pk=batch_id)
        .first()
    )
    if batch is None:
        raise NotFound()
    return batch


def batch_items(batch: IntakeBatch) -> QuerySet[IntakeItem]:
    """The files of a batch: all of one's own batch; of another person's batch, without the right
    to manage every document, only those of the own teams."""
    ctx = _ctx()
    items = IntakeItem.objects.filter(batch=batch)
    own = batch.created_by_id == ctx.user_id
    if not own and not record_scope(ctx, MANAGE, company_id=batch.company_id).everything:
        items = items.filter(version__document__in=scoped(Document.objects.all(), MANAGE, ctx))
    return items.select_related(
        "version", "version__document", "duplicate_of", "duplicate_of__document"
    ).order_by("created_at", "id")


def readable_documents(ids: Iterable[UUID]) -> set[UUID]:
    """Which of these documents the person may see: a duplicate of another team's document is
    reported without saying which document it is."""
    return visibility.visible_among(_ctx(), ids)


def queue(status: str = "") -> QuerySet[DocumentJob]:
    ctx = _ctx()
    _require_manage(ctx)
    rows = scoped(DocumentJob.objects.all(), MANAGE, ctx).select_related("version", "version__document")
    if ctx.active_company_id is not None:
        rows = rows.filter(company_id=ctx.active_company_id)
    if status:
        rows = rows.filter(status=status)
    return rows.order_by("-created_at", "-id")
