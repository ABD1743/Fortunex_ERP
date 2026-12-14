"""Receiving files (guide §2, left column): validate, hash, detect exact duplicates, store once,
create the document and its version, and queue the first processing stage.

The same code receives web uploads, new versions, ZIP and e-mail members (from the worker) and
mailbox attachments (from the mailbox job). Callers hold the transaction: a web upload commits
with the request, a container's members commit together when the whole container is unpacked.
Blobs are written before the rows that point at them; content addressing makes a rolled-back
write harmless (the blob is reused by the next upload of the same content).
"""

from __future__ import annotations

import hashlib
import logging
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F

from fortunex.platform.documents import visibility
from fortunex.platform.documents.domain.rules import (
    MAX_FILES_PER_REQUEST,
    FileKind,
    FileRejected,
    Outcome,
    Source,
    Stage,
    TypeSource,
    check_content,
    check_ole_streams,
    check_ooxml_parts,
    clean_name,
    content_type_for,
    extension_of,
    kind_for_name,
    sniff,
)
from fortunex.platform.documents.models import (
    Document,
    DocumentJob,
    DocumentType,
    DocumentVersion,
    IntakeBatch,
    IntakeItem,
    StoredFile,
)
from fortunex.platform.documents.permissions import UPLOAD
from fortunex.platform.documents.storage.base import content_key, get_store
from fortunex.platform.documents.subjects import get_subject
from fortunex.shared_kernel.application.authorization import has_permission
from fortunex.shared_kernel.application.context import RequestContext
from fortunex.shared_kernel.application.teams import team_directory
from fortunex.shared_kernel.domain.errors import AccessDenied, ValidationFailed

logger = logging.getLogger(__name__)

ALREADY_RECEIVED = "This file was already received."
CHUNK = 1024 * 1024
SNIFF_BYTES = 8192


def max_file_bytes() -> int:
    return int(settings.FORTUNEX.get("DOCUMENT_MAX_FILE_MB", 100)) * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Subject:
    type: str
    id: UUID


@dataclass(slots=True)
class Incoming:
    """A file to receive: a name and a readable binary stream (rewound by the caller)."""

    name: str
    stream: BinaryIO


@dataclass(slots=True)
class Spooled:
    path: Path
    size: int
    sha256: str
    head: bytes


@dataclass(slots=True)
class Target:
    """Where an accepted file goes."""

    company_id: UUID
    group_id: UUID
    source: Source
    actor_id: UUID | None = None
    doc_type: DocumentType | None = None
    subject: Subject | None = None
    comment: str = ""
    business_team_id: UUID | None = None  # None = no team yet
    customer_party_id: UUID | None = None
    document: Document | None = None  # a new version of this document
    parent_version: DocumentVersion | None = None
    parent_item: IntakeItem | None = None


@dataclass(slots=True)
class BatchTotals:
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    items: list[IntakeItem] = field(default_factory=list)


def spool(stream: BinaryIO, limit: int) -> Spooled:
    """Copy ``stream`` to a temporary file while hashing it; refuses empty and oversized files."""
    digest = hashlib.sha256()
    tmp = tempfile.NamedTemporaryFile(prefix="fx-intake-", delete=False)  # noqa: SIM115 (closed below)
    size, head = 0, b""
    try:
        with tmp:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise FileRejected(
                        "file_too_large", f"The file is larger than the {limit // CHUNK} MB limit."
                    )
                if len(head) < SNIFF_BYTES:
                    head += chunk[: SNIFF_BYTES - len(head)]
                digest.update(chunk)
                tmp.write(chunk)
        if size == 0:
            raise FileRejected("file_empty", "The file is empty.")
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise
    return Spooled(Path(tmp.name), size, digest.hexdigest(), head)


def validate(name: str, spooled: Spooled) -> FileKind:
    """Extension, real content and container structure (guide §3). Reads metadata only."""
    kind = kind_for_name(name)
    check_content(kind, name, sniff(spooled.head))
    if kind in (FileKind.XLSX, FileKind.DOCX, FileKind.ZIP):
        try:
            with zipfile.ZipFile(spooled.path) as archive:
                check_ooxml_parts(kind, name, set(archive.namelist()))
        except zipfile.BadZipFile as exc:
            raise FileRejected("file_damaged", f"'{name}' is damaged and could not be opened.") from exc
    elif kind in (FileKind.XLS, FileKind.DOC, FileKind.MSG) and sniff(spooled.head).container == "ole":
        import olefile

        try:
            with olefile.OleFileIO(str(spooled.path)) as ole:
                streams = {"/".join(entry) for entry in ole.listdir(streams=True, storages=True)}
                streams |= {entry[0] for entry in ole.listdir(streams=True, storages=True)}
        except OSError as exc:
            raise FileRejected("file_damaged", f"'{name}' is damaged and could not be opened.") from exc
        check_ole_streams(kind, name, streams)
    return kind


def _stored_file(target: Target, spooled: Spooled, kind: FileKind, name: str) -> StoredFile:
    existing = StoredFile.objects.filter(group_id=target.group_id, sha256=spooled.sha256).first()
    if existing is not None:
        return existing
    key = content_key(spooled.sha256)
    content_type = content_type_for(kind, name)
    get_store().put_file(key, spooled.path, content_type)
    try:
        with transaction.atomic():  # savepoint: a concurrent upload of the same content may win
            return StoredFile.objects.create(
                group_id=target.group_id,
                sha256=spooled.sha256,
                size_bytes=spooled.size,
                kind=kind,
                content_type=content_type,
                storage_key=key,
                created_by_id=target.actor_id,
                updated_by_id=target.actor_id,
            )
    except IntegrityError:
        return StoredFile.objects.get(group_id=target.group_id, sha256=spooled.sha256)


def _first_version_with(company_id: UUID, sha256: str) -> DocumentVersion | None:
    return (
        DocumentVersion.objects.filter(company_id=company_id, sha256=sha256)
        .select_related("document")
        .order_by("created_at")
        .first()
    )


def _title(name: str) -> str:
    ext = extension_of(name)
    return name[: -len(ext)] if ext and len(name) > len(ext) else name


def _create_version(
    target: Target, stored: StoredFile, kind: FileKind, name: str, spooled: Spooled
) -> DocumentVersion:
    document = target.document
    if document is None:
        document = Document(
            company_id=target.company_id,
            title=_title(name),
            business_team_id=target.business_team_id,
            customer_party_id=target.customer_party_id,
            created_by_id=target.actor_id,
            updated_by_id=target.actor_id,
        )
        if target.doc_type is not None:
            document.doc_type = target.doc_type
            document.type_source = TypeSource.USER
        if target.subject is not None:
            document.subject_type, document.subject_id = target.subject.type, target.subject.id
        document.save()
    version_no = document.version_count + 1
    version = DocumentVersion.objects.create(
        company_id=target.company_id,
        document=document,
        version_no=version_no,
        file=stored,
        sha256=spooled.sha256,
        original_name=name,
        size_bytes=spooled.size,
        kind=kind,
        source=target.source,
        parent=target.parent_version,
        comment=target.comment,
        created_by_id=target.actor_id,
        updated_by_id=target.actor_id,
    )
    # Version bookkeeping is the system's, not an edit by a person: no optimistic-lock bump needed
    # beyond the row_version increment, and it must not conflict with a concurrent title edit.
    Document.objects.filter(pk=document.pk).update(
        current_version=version,
        version_count=version_no,
        references=[],
        row_version=F("row_version") + 1,
    )
    DocumentJob.objects.create(company_id=target.company_id, version=version, stage=Stage.SCAN)
    return version


def receive(batch: IntakeBatch, incoming: Incoming, target: Target) -> IntakeItem:
    """Receive one file into ``batch``. Never raises for a bad file: the item says what happened."""
    name = clean_name(incoming.name)
    item = IntakeItem(
        company_id=target.company_id,
        batch=batch,
        parent=target.parent_item,
        original_name=name,
        created_by_id=target.actor_id,
        updated_by_id=target.actor_id,
    )
    spooled: Spooled | None = None
    try:
        kind_for_name(name)  # cheap refusal before reading the stream
        spooled = spool(incoming.stream, max_file_bytes())
        item.size_bytes, item.sha256 = spooled.size, spooled.sha256
        kind = validate(name, spooled)
        if target.document is not None:
            current = target.document.current_version
            if current is not None and current.sha256 == spooled.sha256:
                raise FileRejected("version_identical", "The file is identical to the current version.")
        else:
            earlier = _first_version_with(target.company_id, spooled.sha256)
            if earlier is not None:
                item.outcome, item.duplicate_of = Outcome.DUPLICATE, earlier
                item.reason = ALREADY_RECEIVED  # not as what: it may belong to another team
                item.save()
                return item
        stored = _stored_file(target, spooled, kind, name)
        item.version = _create_version(target, stored, kind, name, spooled)
        item.outcome = Outcome.ACCEPTED
    except FileRejected as rejected:
        item.outcome, item.reason_code, item.reason = Outcome.REJECTED, rejected.code, rejected.message[:500]
    finally:
        if spooled is not None:
            spooled.path.unlink(missing_ok=True)
    item.save()
    return item


def add_totals(batch: IntakeBatch, items: Iterable[IntakeItem]) -> None:
    counts = {Outcome.ACCEPTED: 0, Outcome.DUPLICATE: 0, Outcome.REJECTED: 0}
    n = 0
    for item in items:
        counts[Outcome(item.outcome)] += 1
        n += 1
    IntakeBatch.objects.filter(pk=batch.pk).update(
        file_count=F("file_count") + n,
        accepted_count=F("accepted_count") + counts[Outcome.ACCEPTED],
        duplicate_count=F("duplicate_count") + counts[Outcome.DUPLICATE],
        rejected_count=F("rejected_count") + counts[Outcome.REJECTED],
    )


# --- web uploads -----------------------------------------------------------------------------------
def _upload_target(ctx: RequestContext, source: Source) -> Target:
    if ctx.user_id is None or ctx.group_id is None:
        raise AccessDenied()
    company_id = ctx.active_company_id
    if company_id is None or not ctx.can_access_company(company_id):
        raise ValidationFailed(
            "Choose the company the documents belong to.", code="document_company_required"
        )
    if not has_permission(ctx, UPLOAD, company_id=company_id):
        raise AccessDenied()
    return Target(company_id=company_id, group_id=ctx.group_id, source=source, actor_id=ctx.user_id)


class SuggestedTeam(Enum):
    """The team of an upload that names none: the person's team, when they have exactly one."""

    OWN = "own"


def _team_for(ctx: RequestContext, company_id: UUID, wanted: UUID | SuggestedTeam | None) -> UUID | None:
    if wanted is SuggestedTeam.OWN:
        mine = team_directory().teams_of(ctx)
        only = mine[0].id if len(mine) == 1 else None
        return only if only and visibility.may_give_to(ctx, company_id, only) else None
    if not isinstance(wanted, UUID):
        return None
    if ctx.group_id is None or team_directory().find(wanted, group_id=ctx.group_id) is None:
        raise ValidationFailed(details={"business_team_id": ["Choose an active team."]})
    if not visibility.may_give_to(ctx, company_id, wanted):
        raise ValidationFailed(details={"business_team_id": ["You can only choose a team you work for."]})
    return wanted


def _doc_type(code: str | None) -> DocumentType | None:
    if not code:
        return None
    found = DocumentType.objects.filter(code=code, is_active=True).first()
    if found is None:
        raise ValidationFailed(details={"doc_type": [f"'{code}' is not an active document type."]})
    return found


def receive_upload(
    ctx: RequestContext,
    files: list[Incoming],
    *,
    doc_type: str | None = None,
    subject: Subject | None = None,
    comment: str = "",
    team: UUID | SuggestedTeam | None = SuggestedTeam.OWN,
    source: Source = Source.UPLOAD,
) -> IntakeBatch:
    """Receive files uploaded by the current user into the active company (one batch)."""
    if not files:
        raise ValidationFailed(details={"files": ["Choose at least one file."]})
    if len(files) > MAX_FILES_PER_REQUEST:
        raise ValidationFailed(details={"files": [f"At most {MAX_FILES_PER_REQUEST} files at a time."]})
    target = _upload_target(ctx, source)
    target.doc_type = _doc_type(doc_type)
    target.business_team_id = _team_for(ctx, target.company_id, team)
    target.comment = comment.strip()[:500]
    if subject is not None:
        if not get_subject(subject.type).can_attach(subject.id):
            raise AccessDenied("You cannot add documents to this record.")
        target.subject = subject
    batch = IntakeBatch.objects.create(company_id=target.company_id, source=source)
    items = [receive(batch, f, target) for f in files]
    add_totals(batch, items)
    batch.refresh_from_db()
    return batch


def receive_new_version(
    ctx: RequestContext, document: Document, incoming: Incoming, comment: str = ""
) -> IntakeItem:
    target = _upload_target(ctx, Source.UPLOAD)
    if document.company_id != target.company_id:
        raise ValidationFailed(
            "Switch to the document's company to add a version.", code="document_company_mismatch"
        )
    if not visibility.can_change(ctx, document):
        raise AccessDenied()
    target.document, target.comment = document, comment.strip()[:500]
    batch = IntakeBatch.objects.create(company_id=target.company_id, source=Source.UPLOAD)
    item = receive(batch, incoming, target)
    add_totals(batch, [item])
    return item
