"""The AI work queue: ``ai.extraction_run`` rows, worked by ``process_ai_runs``.

Intake publishes ``DocumentVersionProcessed`` inside its transaction; the subscriber here only
inserts a QUEUED run (quick, no model call). The worker claims one due run at a time with
``FOR UPDATE SKIP LOCKED`` and a lease, runs Classify → Extract outside any transaction (a model
call can take a minute), and writes Validate → Rules → Drafts in one short transaction. Temporary
failures (model or storage down) are retried with back-off; after ``MAX_ATTEMPTS`` the run is
FAILED and the document waits for manual entry. The worker runs as the owner database role.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.docintel import SourceDocument
from fortunex.docintel.evidence import Evidence
from fortunex.docintel.schemas import schema_for
from fortunex.platform.ai import drafts as generator
from fortunex.platform.ai import gateway, intelligence, policies
from fortunex.platform.ai.classification import classify
from fortunex.platform.ai.domain.rules import (
    DEFAULT_GREEN,
    LEASE,
    MAX_ATTEMPTS,
    OPEN_RUN_STATUSES,
    RunStatus,
    retry_delay,
)
from fortunex.platform.ai.extraction import ExtractionResult, NoReader, extract
from fortunex.platform.ai.models import ExtractionRun
from fortunex.platform.ai.permissions import RUN_EXTRACTION, VIEW_DRAFTS
from fortunex.platform.audit import writer as audit
from fortunex.platform.documents import services as documents
from fortunex.platform.documents.events import DocumentTypeConfirmed, DocumentVersionProcessed
from fortunex.platform.documents.models import DocumentVersion
from fortunex.platform.documents.storage.base import StorageError
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AccessDenied, InvalidStateTransition
from fortunex.shared_kernel.infrastructure.scoping import in_scope, scoped

logger = logging.getLogger(__name__)

TEMPORARY = (gateway.AiTemporaryError, StorageError)


# --- queueing ----------------------------------------------------------------------------------------
def worth_queueing(company_id: UUID, doc_type: str) -> bool:
    if doc_type:
        return schema_for(doc_type) is not None and policies.automation_on(company_id, doc_type)
    # No type yet: only the AI classifier could help.
    enabled, _ = gateway.company_setting(company_id)
    return enabled and gateway.provider() is not None


def runs(company_id: UUID) -> QuerySet[ExtractionRun]:
    """The readings of the documents whose drafts the person may see."""
    return scoped(ExtractionRun.objects.filter(company_id=company_id), VIEW_DRAFTS, current_context())


def enqueue(
    *, company_id: UUID, document_id: UUID, version_id: UUID, trigger: str = "INTAKE"
) -> ExtractionRun:
    existing = ExtractionRun.objects.filter(version_id=version_id, status__in=list(OPEN_RUN_STATUSES)).first()
    if existing is not None:
        return existing
    try:
        with transaction.atomic():
            return ExtractionRun.objects.create(
                company_id=company_id, document_id=document_id, version_id=version_id, trigger=trigger
            )
    except IntegrityError:  # queued by someone else at the same moment
        return ExtractionRun.objects.get(version_id=version_id, status__in=list(OPEN_RUN_STATUSES))


def on_version_processed(event: DocumentVersionProcessed) -> None:
    if worth_queueing(event.company_id, event.doc_type):
        enqueue(company_id=event.company_id, document_id=event.document_id, version_id=event.version_id)


def on_type_confirmed(event: DocumentTypeConfirmed) -> None:
    if not worth_queueing(event.company_id, event.doc_type):
        return
    version = DocumentVersion.objects.filter(pk=event.version_id).only("status").first()
    if version is not None and version.status in intelligence.READABLE:
        enqueue(
            company_id=event.company_id,
            document_id=event.document_id,
            version_id=event.version_id,
            trigger="USER",
        )


def request_run(version_id: UUID) -> ExtractionRun:
    """A person asks for the version to be read again (``ai.run_extraction`` on this document, in
    its own company)."""
    version = documents.get_version(version_id)  # not found unless the person may see it
    if not in_scope(version, RUN_EXTRACTION):
        raise AccessDenied()
    if version.status not in intelligence.READABLE:
        raise InvalidStateTransition("Only a scanned and read document can be extracted.")
    run = enqueue(
        company_id=version.company_id, document_id=version.document_id, version_id=version.pk, trigger="USER"
    )
    audit.record(
        action="AI_RUN_QUEUED",
        entity_type="ai.extraction_run",
        entity_id=str(run.pk),
        changes={"version": str(version.pk)},
        company_id=version.company_id,
    )
    return run


# --- the queue ---------------------------------------------------------------------------------------
@dataclass(slots=True)
class WorkResult:
    done: int = 0
    retried: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def _claim(now: datetime) -> ExtractionRun | None:
    """The next due run. A run whose worker died (out of memory, a restart) is taken over when its
    lease ends; after ``MAX_ATTEMPTS`` it is FAILED instead, or one file could stop the queue."""
    while True:
        run = _claim_next(now)
        if run is None or run.status == RunStatus.RUNNING:
            return run
        logger.error("AI run %s was given up: its worker stopped %s times", run.pk, run.attempts)


def _claim_next(now: datetime) -> ExtractionRun | None:
    with transaction.atomic():
        run = (
            ExtractionRun.objects.select_for_update(skip_locked=True)
            .filter(
                Q(status=RunStatus.QUEUED, next_attempt_at__lte=now)
                | Q(status=RunStatus.RUNNING, lease_until__lt=now)
            )
            .order_by("next_attempt_at")
            .first()
        )
        if run is None:
            return None
        if run.attempts >= MAX_ATTEMPTS:
            _close(
                run,
                RunStatus.FAILED,
                code="worker_stopped",
                message=f"The worker stopped while reading this document, {run.attempts} times. "
                "Enter it by hand, or ask IT to look at the file.",
            )
            return run
        run.status, run.attempts, run.lease_until = RunStatus.RUNNING, run.attempts + 1, now + LEASE
        run.started_at = run.started_at or now
        run.save(update_fields=["status", "attempts", "lease_until", "started_at"])
        return run


def _close(run: ExtractionRun, status: RunStatus, *, code: str = "", message: str = "") -> None:
    run.status, run.finished_at, run.lease_until = status, timezone.now(), None
    run.error_code, run.error_message = code[:40], message[:500]
    run.save()


def _still_mine(run: ExtractionRun) -> ExtractionRun | None:
    locked = ExtractionRun.objects.select_for_update().get(pk=run.pk)
    return locked if locked.status == RunStatus.RUNNING and locked.attempts == run.attempts else None


def _finish(
    run: ExtractionRun, status: RunStatus, code: str = "", message: str = "", **fields: object
) -> None:
    with transaction.atomic():
        locked = _still_mine(run)
        if locked is None:
            return
        for name, value in fields.items():
            setattr(locked, name, value)
        _close(locked, status, code=code, message=message)


def run_one(run: ExtractionRun) -> str:
    """Classify, extract and draft one claimed run. Returns 'done', 'retried' or 'failed'."""
    version = DocumentVersion.objects.select_related("file", "document", "document__doc_type").get(
        pk=run.version_id
    )
    company = Company.objects.get(pk=run.company_id)
    enabled, _ = gateway.company_setting(run.company_id)
    if not enabled:
        _finish(run, RunStatus.SKIPPED, "ai_off", "AI is switched off for this company.")
        return "done"
    try:
        source = intelligence.text_only(version)
    except intelligence.NotReadable as exc:
        _finish(run, RunStatus.SKIPPED, "not_readable", str(exc))
        return "done"
    try:
        outcome = classify(version.document, source, green=DEFAULT_GREEN, run_id=run.pk)
    except TEMPORARY as exc:
        return _retry_or_fail(run, str(exc))
    classified = {
        "doc_type": outcome.doc_type,
        "type_source": outcome.source.value if outcome.source else "",
        "classification_confidence": Decimal(str(round(outcome.confidence, 2))),
        "classification": outcome.as_json(),
        "reader": outcome.reader,
        "buyer_format": outcome.buyer_format,
    }
    if not outcome.doc_type:
        _finish(
            run, RunStatus.NO_READER, "no_type", "A person must choose the document type first.", **classified
        )
        return "done"
    found = schema_for(outcome.doc_type)
    if found is None:
        _finish(
            run,
            RunStatus.SKIPPED,
            "no_extractor",
            f"{outcome.doc_type} documents are not extracted yet.",
            **classified,
        )
        return "done"
    if not policies.automation_on(run.company_id, outcome.doc_type):
        _finish(
            run,
            RunStatus.SKIPPED,
            "level_l0",
            f"Automation is off (L0) for {outcome.doc_type}.",
            **classified,
        )
        return "done"

    def _extract(src: SourceDocument) -> ExtractionResult:
        return extract(
            src,
            doc_type=outcome.doc_type,
            reader=outcome.reader,
            buyer_format=outcome.buyer_format,
            company_id=run.company_id,
            group_id=company.group_id,
            run_id=run.pk,
        )

    try:
        if outcome.reader and outcome.reader_needs_file:
            with intelligence.with_file(version, source) as full:
                result = _extract(full)
        else:
            result = _extract(source)
    except NoReader as exc:
        _finish(run, RunStatus.NO_READER, exc.code, str(exc), schema_name=found[0], **classified)
        return "done"
    except TEMPORARY as exc:
        return _retry_or_fail(run, str(exc))
    except Exception as exc:  # a bug or a file no reader expected: retried, then FAILED
        logger.exception("AI run %s crashed", run.pk)
        return _retry_or_fail(run, f"{type(exc).__name__}: {exc}")

    thresholds = policies.thresholds(run.company_id, outcome.doc_type)
    with transaction.atomic():
        locked = _still_mine(run)
        if locked is None:
            return "done"
        for name, value in classified.items():
            setattr(locked, name, value)
        locked.engine, locked.schema_name = result.engine.value, result.schema_name
        locked.reader, locked.buyer_format = result.reader, result.buyer_format or locked.buyer_format
        locked.prompt_version_id, locked.model = result.prompt_version_id, result.model[:80]
        locked.checks = [c.as_json() for c in result.file_checks]
        locked.record_count = len(result.records)
        locked.save()
        generator.generate(
            locked,
            [generator.GeneratedRecord(r.payload, [c.as_json() for c in r.checks]) for r in result.records],
            evidence=Evidence(source),
            green=thresholds.green,
            amber=thresholds.amber,
            group_id=company.group_id,
        )
        message = "" if result.records else "; ".join(c.message for c in result.file_checks)[:500]
        _close(locked, RunStatus.DONE, code="" if result.records else "nothing_read", message=message)
    return "done"


def _retry_or_fail(run: ExtractionRun, error: str) -> str:
    with transaction.atomic():
        locked = ExtractionRun.objects.select_for_update().get(pk=run.pk)
        if locked.status != RunStatus.RUNNING:
            return "done"
        if locked.attempts >= MAX_ATTEMPTS:
            _close(
                locked,
                RunStatus.FAILED,
                code="failed",
                message=f"Gave up after {locked.attempts} attempts: {error}",
            )
            return "failed"
        locked.status, locked.lease_until = RunStatus.QUEUED, None
        locked.next_attempt_at = timezone.now() + retry_delay(locked.attempts)
        locked.error_message = error[:500]
        locked.save(update_fields=["status", "lease_until", "next_attempt_at", "error_message"])
        return "retried"


def work(duration: float = 0.0, max_runs: int = 200, idle_sleep: float = 2.0) -> WorkResult:
    """Process due runs. With ``duration`` > 0 keep polling until that many seconds have passed."""
    result = WorkResult()
    deadline = time.monotonic() + duration
    while result.done + result.retried + result.failed < max_runs:
        run = _claim(timezone.now())
        if run is None:
            if time.monotonic() + idle_sleep >= deadline:
                break
            time.sleep(idle_sleep)
            continue
        try:
            outcome = run_one(run)
        except Exception as exc:  # never let one run stop the worker
            logger.exception("AI run %s failed", run.pk)
            outcome = _retry_or_fail(run, f"{type(exc).__name__}: {exc}")
        if outcome == "done":
            result.done += 1
        elif outcome == "retried":
            result.retried += 1
        else:
            result.failed += 1
            result.errors.append(str(run.pk))
    return result
