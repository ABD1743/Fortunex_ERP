"""The processing queue (guide §2): SCAN → UNPACK or READ → CLASSIFY, one ``core.document_job`` row
per stage of a version.

A worker claims one due job at a time with ``FOR UPDATE SKIP LOCKED``, marks it RUNNING with a
lease and commits; the stage then runs **outside** a transaction (downloads, scanning, OCR can
take minutes) and records its result in one short transaction that also queues the next stage.
A worker that dies leaves its job RUNNING; another worker takes it again once the lease expires.
Temporary failures are retried with back-off; after ``MAX_ATTEMPTS`` the version is FAILED and
its uploader is told. The worker runs as the owner database role (jobs are cross-company).
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from fortunex.platform.documents import intake
from fortunex.platform.documents.domain.classification import (
    DUPLICATE_FAMILY,
    Classification,
    DocType,
    DocumentText,
    classify,
    duplicate_keys,
)
from fortunex.platform.documents.domain.rules import (
    CONTAINER_KINDS,
    LEASE,
    MAX_ATTEMPTS,
    SCAN_POLL,
    SCAN_VERDICT_WAIT,
    DocumentStatus,
    FileKind,
    JobStatus,
    Outcome,
    ScanStatus,
    Source,
    Stage,
    TextStatus,
    TypeSource,
    VersionStatus,
    retry_delay,
)
from fortunex.platform.documents.events import DocumentVersionBlocked, DocumentVersionProcessed
from fortunex.platform.documents.models import (
    Document,
    DocumentJob,
    DocumentType,
    DocumentVersion,
    IntakeItem,
    StoredFile,
)
from fortunex.platform.documents.ocr.base import OcrUnavailable, get_ocr
from fortunex.platform.documents.reading.containers import EmailInfo, unpack
from fortunex.platform.documents.reading.readers import Page, ReadResult, UnreadableFile, read_file
from fortunex.platform.documents.scanning.base import ScanUnavailable, get_scanner
from fortunex.platform.documents.storage.base import StorageError, get_store, text_key
from fortunex.shared_kernel.application.events import publish

logger = logging.getLogger(__name__)


class RetryLater(Exception):
    """Re-run the stage at ``at`` without counting an attempt (e.g. a scan verdict not ready yet)."""

    def __init__(self, at: datetime) -> None:
        super().__init__(at.isoformat())
        self.at = at


TEMPORARY = (ScanUnavailable, OcrUnavailable, StorageError)


@dataclass(slots=True)
class WorkResult:
    done: int = 0
    retried: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


# --- queue mechanics -------------------------------------------------------------------------------
def _claim(now: datetime) -> DocumentJob | None:
    """The next due job. A job whose worker died is taken over when its lease ends; after
    ``MAX_ATTEMPTS`` it is FAILED instead, or one file could stop the queue."""
    while True:
        job = _claim_next(now)
        if job is None or job.status == JobStatus.RUNNING:
            return job
        logger.error("document job %s (%s) was given up: its worker stopped", job.pk, job.stage)


def _claim_next(now: datetime) -> DocumentJob | None:
    with transaction.atomic():
        job = (
            DocumentJob.objects.select_for_update(skip_locked=True)
            .filter(
                Q(status=JobStatus.PENDING, next_attempt_at__lte=now)
                | Q(status=JobStatus.RUNNING, lease_until__lt=now)
            )
            .order_by("next_attempt_at")
            .first()
        )
        if job is None:
            return None
        if job.attempts >= MAX_ATTEMPTS:
            error = f"the worker stopped while handling this file, {job.attempts} times"
            job.status, job.finished_at, job.lease_until = JobStatus.FAILED, now, None
            job.last_error = error
            job.save(update_fields=["status", "finished_at", "lease_until", "last_error"])
            _block(job.version, VersionStatus.FAILED, f"Processing failed: {error}")
            return job
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.lease_until = now + LEASE
        job.started_at = now
        job.save(update_fields=["status", "attempts", "lease_until", "started_at"])
        return job


def _finish(job: DocumentJob, next_stage: Stage | None) -> None:
    """Inside the stage's result transaction: close this job and queue the next stage."""
    job.status, job.finished_at, job.lease_until, job.last_error = JobStatus.DONE, timezone.now(), None, ""
    job.save(update_fields=["status", "finished_at", "lease_until", "last_error"])
    if next_stage is not None:
        DocumentJob.objects.get_or_create(
            version_id=job.version_id, stage=next_stage, defaults={"company_id": job.company_id}
        )


def _set_version(version: DocumentVersion, status: VersionStatus, reason: str = "", **fields: object) -> None:
    version.status = status
    version.status_reason = reason[:500]
    for name, value in fields.items():
        setattr(version, name, value)
    version.save(update_fields=["status", "status_reason", *fields])


def _event_base(version: DocumentVersion) -> dict[str, Any]:
    return {
        "company_id": version.company_id,
        "document_id": version.document_id,
        "version_id": version.pk,
        "version_no": version.version_no,
        "title": version.document.title,
        "uploaded_by_id": version.created_by_id,
    }


def _block(version: DocumentVersion, status: VersionStatus, reason: str) -> None:
    _set_version(version, status, reason, processed_at=timezone.now())
    publish(
        DocumentVersionBlocked(
            **_event_base(version), reason=reason, infected=status == VersionStatus.INFECTED
        )
    )


def _retry_or_fail(job: DocumentJob, error: str, now: datetime) -> bool:
    """Returns True when the job will be retried."""
    with transaction.atomic():
        job = DocumentJob.objects.select_for_update().get(pk=job.pk)
        job.last_error, job.lease_until = error[:300], None
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.finished_at = JobStatus.FAILED, now
            job.save(update_fields=["status", "finished_at", "last_error", "lease_until"])
            _block(job.version, VersionStatus.FAILED, f"Processing failed: {error}"[:500])
            return False
        job.status, job.next_attempt_at = JobStatus.PENDING, now + retry_delay(job.attempts)
        job.save(update_fields=["status", "next_attempt_at", "last_error", "lease_until"])
        return True


def _postpone(job: DocumentJob, at: datetime) -> None:
    DocumentJob.objects.filter(pk=job.pk).update(
        status=JobStatus.PENDING, next_attempt_at=at, lease_until=None, attempts=max(job.attempts - 1, 0)
    )


def run_job(job: DocumentJob, now: datetime | None = None) -> str:
    """Run one claimed job. Returns 'done', 'retried' or 'failed'."""
    now = now or timezone.now()
    handler = _STAGES[Stage(job.stage)]
    try:
        handler(job)
        return "done"
    except RetryLater as later:
        _postpone(job, later.at)
        return "retried"
    except TEMPORARY as exc:
        logger.warning("document job %s (%s) failed: %s", job.pk, job.stage, exc)
        return "retried" if _retry_or_fail(job, str(exc), now) else "failed"
    except Exception as exc:  # a bug or bad data: retried like a temporary error, then FAILED
        logger.exception("document job %s (%s) crashed", job.pk, job.stage)
        return "retried" if _retry_or_fail(job, f"{type(exc).__name__}: {exc}", now) else "failed"


def work(duration: float = 0.0, max_jobs: int = 500, idle_sleep: float = 2.0) -> WorkResult:
    """Process due jobs. With ``duration`` > 0 keep polling until that many seconds have passed."""
    result = WorkResult()
    deadline = time.monotonic() + duration
    while result.done + result.retried + result.failed < max_jobs:
        job = _claim(timezone.now())
        if job is None:
            if time.monotonic() + idle_sleep >= deadline:
                break
            time.sleep(idle_sleep)
            continue
        outcome = run_job(job)
        if outcome == "done":
            result.done += 1
        elif outcome == "retried":
            result.retried += 1
        else:
            result.failed += 1
            result.errors.append(f"{job.stage} {job.version_id}")
    return result


def retry_version(version: DocumentVersion) -> None:
    """Queue a FAILED version's failed stage again (people asked for it)."""
    failed = DocumentJob.objects.filter(version=version, status=JobStatus.FAILED).first()
    if version.status != VersionStatus.FAILED or failed is None:
        from fortunex.shared_kernel.domain.errors import InvalidStateTransition

        raise InvalidStateTransition("Only failed documents can be processed again.")
    DocumentJob.objects.filter(pk=failed.pk).update(
        status=JobStatus.PENDING, attempts=0, next_attempt_at=timezone.now(), last_error="", finished_at=None
    )
    _set_version(version, VersionStatus.PROCESSING, "Queued again")


# --- helpers ---------------------------------------------------------------------------------------
def _download(stored: StoredFile, folder: Path) -> Path:
    path = folder / "content"
    get_store().download_to(stored.storage_key, path)
    return path


def _locked(job: DocumentJob) -> tuple[DocumentJob, DocumentVersion, StoredFile]:
    """Re-read the job, its version and file under lock inside the result transaction."""
    job = DocumentJob.objects.select_for_update().get(pk=job.pk)
    version = DocumentVersion.objects.select_for_update().get(pk=job.version_id)
    stored = StoredFile.objects.select_for_update().get(pk=version.file_id)
    return job, version, stored


def _still_mine(job: DocumentJob) -> bool:
    return job.status == JobStatus.RUNNING


# --- SCAN ------------------------------------------------------------------------------------------
def _scan(job: DocumentJob) -> None:
    version = DocumentVersion.objects.select_related("file").get(pk=job.version_id)
    stored = version.file
    if stored.scan_status == ScanStatus.PENDING:
        DocumentVersion.objects.filter(pk=version.pk, status=VersionStatus.RECEIVED).update(
            status=VersionStatus.SCANNING
        )
        folder = Path(tempfile.mkdtemp(prefix="fx-scan-"))
        try:
            scanner = get_scanner()
            path = _download(stored, folder) if scanner.engine in ("clamav",) else folder / "unused"
            verdict = scanner.scan(stored.storage_key, path)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        if verdict.status == "PENDING":
            if timezone.now() - stored.created_at > SCAN_VERDICT_WAIT:
                raise ScanUnavailable("No malware scan verdict after 30 minutes")
            raise RetryLater(timezone.now() + SCAN_POLL)
    else:
        verdict = None
    with transaction.atomic():
        job, version, stored = _locked(job)
        if not _still_mine(job):
            return
        if verdict is not None and stored.scan_status == ScanStatus.PENDING:
            stored.scan_status, stored.scan_engine = verdict.status, verdict.engine
            stored.scan_detail, stored.scanned_at = verdict.detail[:300], timezone.now()
            stored.save(update_fields=["scan_status", "scan_engine", "scan_detail", "scanned_at"])
        if stored.scan_status == ScanStatus.INFECTED:
            _finish(job, None)
            _block(version, VersionStatus.INFECTED, stored.scan_detail or "Malware found")
            return
        if stored.scan_status != ScanStatus.CLEAN:
            raise ScanUnavailable(f"Scan ended as {stored.scan_status}")
        _set_version(version, VersionStatus.PROCESSING)
        _finish(job, Stage.UNPACK if FileKind(version.kind) in CONTAINER_KINDS else Stage.READ)


# --- READ ------------------------------------------------------------------------------------------
def _read_with_ocr(path: Path, stored: StoredFile) -> tuple[ReadResult, TextStatus]:
    try:
        result = read_file(path, FileKind(stored.kind))
    except UnreadableFile as exc:
        return ReadResult(FileKind(stored.kind), notes=[str(exc)]), TextStatus.FAILED
    pages = result.ocr_pages
    if not pages:
        return result, TextStatus.DONE
    ocr = get_ocr()
    if ocr is None:
        result.notes.append(f"{len(pages)} scanned page(s) could not be read: OCR is not switched on.")
        return result, TextStatus.NEEDS_OCR
    found = {
        p.no: p.text
        for p in ocr.read(path, stored.content_type, pages if stored.kind == FileKind.PDF else None)
    }
    for page in result.pages:
        if page.needs_ocr and page.no in found:
            page.text, page.source, page.needs_ocr = found[page.no].strip(), "ocr", False
    return result, TextStatus.DONE


def _read(job: DocumentJob) -> None:
    version = DocumentVersion.objects.select_related("file").get(pk=job.version_id)
    stored = version.file
    result: ReadResult | None = None
    status = TextStatus(stored.text_status)
    if status == TextStatus.PENDING:
        folder = Path(tempfile.mkdtemp(prefix="fx-read-"))
        try:
            result, status = _read_with_ocr(_download(stored, folder), stored)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        key = text_key(stored.sha256)
        get_store().put_bytes(
            key, json.dumps(result.as_json(), ensure_ascii=False).encode(), "application/json"
        )
    with transaction.atomic():
        job, version, stored = _locked(job)
        if not _still_mine(job):
            return
        if result is not None and stored.text_status == TextStatus.PENDING:
            stored.text_status, stored.text_key = status, text_key(stored.sha256)
            stored.page_count = len(result.pages) or None
            stored.sheet_count = len(result.sheets) or None
            stored.char_count = result.char_count
            stored.ocr_pages = sum(1 for p in result.pages if p.source == "ocr")
            stored.read_notes = result.notes[:20]
            stored.save(
                update_fields=[
                    "text_status",
                    "text_key",
                    "page_count",
                    "sheet_count",
                    "char_count",
                    "ocr_pages",
                    "read_notes",
                ]
            )  # fmt: skip
        _finish(job, Stage.CLASSIFY)


def load_text(stored: StoredFile) -> ReadResult | None:
    if not stored.text_key:
        return None
    return ReadResult.from_json(json.loads(get_store().get_bytes(stored.text_key)))


# --- CLASSIFY --------------------------------------------------------------------------------------
def _possible_duplicate(
    version: DocumentVersion, doc_type: DocType, references: tuple[str, ...]
) -> DocumentVersion | None:
    keys = duplicate_keys(doc_type, references)
    if not keys:
        return None
    family = [t.value for t in DUPLICATE_FAMILY.get(doc_type, frozenset({doc_type}))]
    return (
        DocumentVersion.objects.filter(
            company_id=version.company_id,
            detected_type__in=family,
            references__has_any_keys=keys,
            document__status=DocumentStatus.ACTIVE,
            document__current_version=F("pk"),
        )
        .exclude(document_id=version.document_id)
        .order_by("created_at")
        .first()
    )


def _decide(
    version: DocumentVersion, document: Document, found: Classification, reasons: list[str]
) -> VersionStatus:
    """Apply the classification to the document; returns the version status."""
    if document.type_source == TypeSource.USER and document.doc_type is not None:
        if found.doc_type and found.doc_type.value != document.doc_type.code:
            reasons.append(
                f"Looks like {found.doc_type.value.replace('_', ' ').lower()}; the chosen type was kept."
            )
        return VersionStatus.READY
    if found.doc_type is None:
        if found.candidates:
            names = " or ".join(c.doc_type.value.replace("_", " ").lower() for c in found.candidates[:2])
            reasons.append(f"Not sure whether this is a {names}. Choose the type.")
        else:
            reasons.append("No known document type was recognised. Choose the type, or keep it as Other.")
        return VersionStatus.NEEDS_REVIEW
    doc_type = DocumentType.objects.filter(
        group_id=version.file.group_id, code=found.doc_type.value, is_active=True
    ).first()
    if doc_type is None:
        reasons.append(f"Recognised as {found.doc_type.value}, but that type is not active. Choose the type.")
        return VersionStatus.NEEDS_REVIEW
    Document.objects.filter(pk=document.pk).update(
        doc_type=doc_type,
        type_source=TypeSource.RULES,
        type_confidence=Decimal(str(round(found.confidence * 100, 2))),
        row_version=F("row_version") + 1,
    )
    return VersionStatus.READY


def _classify(job: DocumentJob) -> None:
    version = DocumentVersion.objects.select_related("file", "document").get(pk=job.version_id)
    result = load_text(version.file)
    doc = (result.as_document_text(version.original_name) if result else None) or DocumentText(
        version.original_name, FileKind(version.kind)
    )
    found = classify(doc)
    with transaction.atomic():
        job, version, stored = _locked(job)
        if not _still_mine(job):
            return
        document = Document.objects.select_for_update().get(pk=version.document_id)
        reasons: list[str] = []
        if stored.text_status in (TextStatus.FAILED, TextStatus.NEEDS_OCR) and stored.read_notes:
            reasons.append(str(stored.read_notes[0]))
        status = _decide(version, document, found, reasons)
        duplicate = _possible_duplicate(version, found.doc_type, found.references) if found.doc_type else None
        if duplicate is not None:
            status = VersionStatus.NEEDS_REVIEW
            shared = ", ".join(duplicate_keys(found.doc_type, found.references))[:120]  # type: ignore[arg-type]
            # Not of which document: it may belong to a team the reader does not work for.
            reasons.append(f"Possible duplicate of a document already received (same {shared}).")
        _set_version(
            version,
            status,
            " ".join(reasons),
            detected_type=found.doc_type.value if found.doc_type else "",
            detected_confidence=Decimal(str(round(found.confidence * 100, 2))),
            classification=found.as_json(),
            references=list(found.references),
            possible_duplicate_of=duplicate,
            processed_at=timezone.now(),
        )
        if document.current_version_id == version.pk:
            Document.objects.filter(pk=document.pk).update(references=list(found.references))
        _finish(job, None)
        document.refresh_from_db(fields=["doc_type", "title"])
        publish(
            DocumentVersionProcessed(
                **_event_base(version),
                doc_type=document.doc_type.code if document.doc_type else "",
                confidence=found.confidence,
                needs_review=status == VersionStatus.NEEDS_REVIEW,
                possible_duplicate_of_id=duplicate.pk if duplicate else None,
            )
        )


# --- UNPACK ----------------------------------------------------------------------------------------
def _archive_depth(version: DocumentVersion) -> int:
    depth, parent = 0, version.parent
    while parent is not None:
        if parent.kind == FileKind.ZIP:
            depth += 1
        parent = parent.parent
    return depth


def _unpack(job: DocumentJob) -> None:
    version = DocumentVersion.objects.select_related("file", "document").get(pk=job.version_id)
    stored = version.file
    folder = Path(tempfile.mkdtemp(prefix="fx-container-"))
    workdir: Path | None = None
    try:
        path = _download(stored, folder)
        try:
            info, members, workdir = unpack(
                path, FileKind(version.kind), _archive_depth(version), intake.max_file_bytes()
            )
            member_list = list(members)
            failure = ""
        except UnreadableFile as exc:
            info, member_list, failure = None, [], str(exc)
        with transaction.atomic():
            job, version, stored = _locked(job)
            if not _still_mine(job):
                return
            if failure:
                _finish(job, None)
                _set_version(version, VersionStatus.NEEDS_REVIEW, failure, processed_at=timezone.now())
                return
            parent_item = (
                IntakeItem.objects.filter(version=version)
                .select_related("batch")
                .order_by("created_at")
                .first()
            )
            if parent_item is None:
                raise StorageError("The container has no intake record")
            target = intake.Target(
                company_id=version.company_id,
                group_id=stored.group_id,
                source=Source.ARCHIVE,
                actor_id=version.created_by_id,
                subject=intake.Subject(version.document.subject_type, version.document.subject_id)
                if version.document.subject_id
                else None,
                business_team_id=version.document.business_team_id,
                customer_party_id=version.document.customer_party_id,
                parent_version=version,
                parent_item=parent_item,
            )
            items = []
            for member in member_list:
                if member.rejected is not None or member.path is None:
                    rejected = member.rejected
                    items.append(
                        IntakeItem.objects.create(
                            company_id=version.company_id,
                            batch=parent_item.batch,
                            parent=parent_item,
                            original_name=member.name,
                            outcome=Outcome.REJECTED,
                            reason_code=rejected.code if rejected else "file_unreadable",
                            reason=(rejected.message if rejected else "Unreadable")[:500],
                            created_by_id=version.created_by_id,
                        )
                    )
                    continue
                with open(member.path, "rb") as stream:
                    items.append(
                        intake.receive(parent_item.batch, intake.Incoming(member.name, stream), target)
                    )
            intake.add_totals(parent_item.batch, items)
            accepted = sum(1 for i in items if i.outcome == Outcome.ACCEPTED)
            duplicates = sum(1 for i in items if i.outcome == Outcome.DUPLICATE)
            rejected_n = len(items) - accepted - duplicates
            summary = (
                f"{len(items)} file(s): {accepted} accepted, {duplicates} duplicate(s), {rejected_n} refused."
            )
            if info is not None:
                sender, subject = info.sender or "unknown sender", info.subject or "(no subject)"
                summary = f"E-mail from {sender}: {subject}. {summary}"
                for note in info.notes[:3]:
                    summary += f" {note}"
                _store_email_text(stored, info)
            elif stored.text_status == TextStatus.PENDING:
                stored.text_status = TextStatus.NONE
                stored.save(update_fields=["text_status"])
            _finish(job, None)
            _set_version(version, VersionStatus.UNPACKED, summary, processed_at=timezone.now())
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)


def _store_email_text(stored: StoredFile, info: EmailInfo) -> None:
    """Keep sender, subject and body as context (never as instructions)."""
    if stored.text_status != TextStatus.PENDING:
        return
    header = "\n".join(
        f"{k}: {v}" for k, v in (("From", info.sender), ("Subject", info.subject), ("Date", info.sent)) if v
    )
    result = ReadResult(FileKind(stored.kind))
    result.pages.append(Page(1, f"{header}\n\n{info.body}".strip()))
    key = text_key(stored.sha256)
    get_store().put_bytes(key, json.dumps(result.as_json(), ensure_ascii=False).encode(), "application/json")
    stored.text_status, stored.text_key, stored.page_count, stored.char_count = (
        TextStatus.DONE,
        key,
        1,
        result.char_count,
    )
    stored.save(update_fields=["text_status", "text_key", "page_count", "char_count"])


_STAGES: dict[Stage, Callable[[DocumentJob], None]] = {
    Stage.SCAN: _scan,
    Stage.UNPACK: _unpack,
    Stage.READ: _read,
    Stage.CLASSIFY: _classify,
}
