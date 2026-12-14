"""Draft Generator (AI-native §4.2 ⑥, §5, §6).

``assess`` is the one place where a payload becomes a judged draft: normalise → validate → match
master data → business rules → field and draft confidence. It runs when the engine generates a
draft and again after every correction, so the reviewer always sees the current verdict.

``generate`` turns an extraction result into drafts (one per record), supersedes the open drafts of
older versions of the same document, and writes the field rows with their evidence.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db.models import Q
from django.utils import timezone

from fortunex.docintel.evidence import SUPPORT_FOUND, Evidence, flatten, is_empty, support
from fortunex.docintel.schemas import (
    DERIVED_FIELDS,
    REQUIRED_FIELDS,
    SCHEMAS,
    in_schema_order,
    label,
    matches,
)
from fortunex.platform.ai import matching, ownership
from fortunex.platform.ai.domain.confidence import FieldScore, band, draft_confidence, is_required, rule_cap
from fortunex.platform.ai.domain.dedupe import base_number, order_key
from fortunex.platform.ai.domain.rules import (
    COMMITTED_DRAFT_STATUSES,
    OPEN_DRAFT_STATUSES,
    Band,
    DraftStatus,
    Engine,
)
from fortunex.platform.ai.models import Draft, ExtractionField, ExtractionRun
from fortunex.platform.ai.validation import Issue, normalise, validate
from fortunex.platform.audit import writer as audit
from fortunex.platform.documents.models import Document
from fortunex.platform.rules import engine as rules
from fortunex.platform.rules.engine import Outcome, RuleContext, RuleResult
from fortunex.platform.rules.services import settings_for


@dataclass(slots=True)
class FieldRow:
    path: str
    value: Any
    extracted_value: Any
    support: int
    match_score: int | None
    rule_cap: int
    required: bool
    locator: dict[str, Any] | None
    corrected: bool = False
    corrected_by_id: UUID | None = None
    corrected_at: datetime | None = None

    @property
    def confidence(self) -> int:
        return FieldScore(self.path, self.support, self.match_score, self.rule_cap, self.required).confidence


@dataclass(slots=True)
class Assessment:
    payload: dict[str, Any]
    issues: list[Issue]
    matches: dict[str, Any]
    rule_results: list[RuleResult]
    fields: list[FieldRow]
    confidence: int
    band: Band
    blocking: bool
    duplicates: list[dict[str, str]] = field(default_factory=list)
    dedupe_key: str = ""

    def counts(self, green: int, amber: int) -> dict[str, int]:
        out = {b.value: 0 for b in Band}
        for f in self.fields:
            out[band(f.confidence, green, amber).value] += 1
        return out


@dataclass(frozen=True, slots=True)
class Previous:
    """What a field already had before a re-assessment (kept across corrections)."""

    extracted_value: Any
    value: Any
    support: int
    locator: dict[str, Any] | None
    corrected: bool
    corrected_by_id: UUID | None
    corrected_at: datetime | None


def _as_fact(d: Draft) -> dict[str, str]:
    return {"id": str(d.pk), "title": d.title, "status": d.status, "ref": d.saved_ref, "po": d.reference}


def _duplicates(dedupe_key: str, *, company_id: UUID, exclude_draft: UUID | None) -> list[dict[str, str]]:
    """Other drafts of the same order, whatever document they came from (the same one read again
    included): those on their way into the ERP or saved first."""
    if not dedupe_key:
        return []
    rows = Draft.objects.filter(
        company_id=company_id, dedupe_key=dedupe_key, status__in=[*OPEN_DRAFT_STATUSES, DraftStatus.SAVED]
    )
    if exclude_draft is not None:
        rows = rows.exclude(pk=exclude_draft)
    found = list(rows.only("pk", "title", "status", "saved_ref", "reference")[:20])
    found.sort(key=lambda d: d.status not in COMMITTED_DRAFT_STATUSES)
    return [_as_fact(d) for d in found[:5]]


def _same_order(
    payload: Mapping[str, Any],
    *,
    dedupe_key: str,
    company_id: UUID,
    run_id: UUID | None,
    exclude_draft: UUID | None,
) -> list[dict[str, str]]:
    """The same shipment under another document number: a proforma ("…FOT-4") and the portal PO
    ("…FOT/1") share the number's stem, the pieces and the amount (Hub: the PO is dropped when its PI
    is there). Records of one file are separate deliveries, never each other's copy."""
    base = base_number(payload.get("po_number"))
    pieces, amount = payload.get("total_quantity"), payload.get("total_amount")
    if not dedupe_key or len(base) < 5 or not pieces or not amount:
        return []
    rows = Draft.objects.filter(
        company_id=company_id,
        schema_name="BUYER_ORDER",
        reference__istartswith=base,
        status__in=[*OPEN_DRAFT_STATUSES, DraftStatus.SAVED],
    ).exclude(dedupe_key=dedupe_key)
    if run_id is not None:
        rows = rows.exclude(run_id=run_id)
    if exclude_draft is not None:
        rows = rows.exclude(pk=exclude_draft)
    return [
        _as_fact(d)
        for d in rows.only("pk", "title", "status", "saved_ref", "reference", "payload")[:50]
        if base_number(d.reference).casefold() == base.casefold()
        and d.payload.get("total_quantity") == pieces
        and abs(float(d.payload.get("total_amount") or 0) - float(amount)) <= 0.05
    ]


def assess(
    *,
    schema_name: str,
    payload: dict[str, Any],
    engine: Engine,
    reader_checks: Iterable[dict[str, Any]],
    classification_confidence: float,
    company_id: UUID,
    group_id: UUID,
    green: int,
    amber: int,
    evidence: Evidence | None = None,
    previous: Mapping[str, Previous] | None = None,
    corrected_paths: Iterable[str] = (),
    run_id: UUID | None = None,
    draft_id: UUID | None = None,
) -> Assessment:
    clean = in_schema_order(SCHEMAS[schema_name], normalise(schema_name, payload))
    issues = validate(schema_name, clean)
    found = matching.match_payload(schema_name, clean, group_id=group_id, company_id=company_id)
    dedupe_key = order_key(schema_name, clean, found)
    duplicates = _duplicates(dedupe_key, company_id=company_id, exclude_draft=draft_id)
    corrected = set(corrected_paths)
    previous = previous or {}
    corrected |= {path for path, p in previous.items() if p.corrected}
    derived = DERIVED_FIELDS.get(schema_name, frozenset())

    sourced: list[tuple[str, Any, dict[str, Any] | None, int]] = []  # path, value, where, support
    for path, value in flatten(clean):
        before = previous.get(path)
        if before is not None and path not in corrected:
            locator, sup = before.locator, before.support if before.value == value else 100
        elif path in corrected or before is not None:
            locator, sup = before.locator if before else None, 100 if value not in (None, "") else 0
        else:
            loc = evidence.locate(value) if evidence is not None else None
            locator = loc.as_json() if loc else None
            sup = support(value, loc, fixed_reader=engine is Engine.FIXED_READER)
        if any(matches(p, path) for p in derived):
            sup = 100  # computed from the other fields; judged through them and the total rules
        sourced.append((path, value, locator, int(sup)))

    changed = {
        path for path in corrected if path not in previous or _value_differs(previous[path], path, clean)
    }
    facts = {
        "matches": found,
        "matcher_kinds": {m["kind"] for m in found.values()} | _registered_kinds(schema_name),
        "reader_checks": list(reader_checks),
        # a value a person only confirmed does not answer a reader's error: the document still says so
        "corrected_paths": sorted(changed),
        "duplicates": duplicates,
        "same_order": _same_order(
            clean, dedupe_key=dedupe_key, company_id=company_id, run_id=run_id, exclude_draft=draft_id
        ),
        "unsupported": [
            {"path": path, "value": value}
            for path, value, _, sup in sourced
            if not is_empty(value) and sup < SUPPORT_FOUND
        ],
        "today": timezone.localdate().isoformat(),
    }
    results = rules.evaluate(
        schema_name, clean, RuleContext(company_id, group_id, settings_for(company_id), facts)
    )
    errors = [i.path for i in issues] + [p for r in results if r.outcome is Outcome.ERROR for p in r.paths]
    warnings = [p for r in results if r.outcome is Outcome.WARNING for p in r.paths]
    required_patterns = REQUIRED_FIELDS.get(schema_name, ())

    rows: list[FieldRow] = []
    for path, value, locator, sup in sourced:
        before = previous.get(path)
        is_corrected = path in corrected
        match_score = found[path]["score"] if path in found else None
        rows.append(
            FieldRow(
                path=path,
                value=value,
                extracted_value=before.extracted_value
                if before is not None
                else (None if is_corrected else value),
                support=sup,
                match_score=int(match_score) if match_score is not None else None,
                rule_cap=rule_cap(path, errors, warnings),
                required=is_required(path, required_patterns),
                locator=locator,
                corrected=is_corrected,
                corrected_by_id=before.corrected_by_id if before is not None and before.corrected else None,
                corrected_at=before.corrected_at if before is not None and before.corrected else None,
            )
        )
    missing = [p for p in required_patterns if "*" not in p and not any(r.path == p for r in rows)]
    scores = [FieldScore(r.path, r.support, r.match_score, r.rule_cap, r.required) for r in rows]
    confidence = 0 if missing else draft_confidence(classification_confidence, scores)
    blocking = bool(issues) or rules.blocking(results)
    return Assessment(
        payload=clean,
        issues=issues,
        matches=found,
        rule_results=results,
        fields=rows,
        confidence=confidence,
        band=band(confidence, green, amber),
        blocking=blocking,
        duplicates=duplicates,
        dedupe_key=dedupe_key,
    )


def _value_differs(before: Previous, path: str, payload: Mapping[str, Any]) -> bool:
    """The payload's value is not what the engine read (a correction), as opposed to a confirmation."""
    return value_at(payload, path) != before.extracted_value


def value_at(payload: Mapping[str, Any], path: str) -> Any:
    parts = path.split(".")
    if len(parts) == 1:
        return payload.get(parts[0])
    for line in payload.get("lines") or []:
        if isinstance(line, dict) and line.get("key") == parts[1] and len(parts) > 2:
            return (line.get("sizes") or {}).get(parts[3]) if parts[2] == "sizes" else line.get(parts[2])
    return None


def _registered_kinds(schema_name: str) -> set[str]:
    with matching._lock:
        registered = set(matching._matchers)
    return {kind for kind in matching.MATCH_FIELDS.get(schema_name, {}).values() if kind in registered}


def reference_of(payload: Mapping[str, Any]) -> str:
    return str(payload.get("po_number") or "").strip()[:60] or "—"


def title_of(doc_type: str, payload: Mapping[str, Any]) -> str:
    buyer = str(payload.get("buyer_name") or "").strip()
    label = re.sub(r"\bPo\b", "PO", doc_type.replace("_", " ").title())  # "Buyer PO", as in the screens
    return (f"{label} {reference_of(payload)}" + (f" · {buyer}" if buyer else ""))[:200]


def apply(draft: Draft, a: Assessment) -> None:
    """Copy an assessment onto a draft (not saved)."""
    draft.payload = a.payload
    draft.validation_issues = [i.as_json() for i in a.issues]
    draft.rule_results = [r.as_json() for r in a.rule_results if r.outcome is not Outcome.PASS]
    draft.matches = a.matches
    draft.blocking = a.blocking
    draft.confidence = Decimal(a.confidence)
    draft.band = a.band.value
    draft.reference = reference_of(a.payload)
    draft.dedupe_key = a.dedupe_key
    draft.title = title_of(draft.doc_type, a.payload)[:200]


def write_fields(draft: Draft, rows: list[FieldRow], *, replace: bool) -> None:
    if replace:
        ExtractionField.objects.filter(draft=draft).delete()
    ExtractionField.objects.bulk_create(
        ExtractionField(
            company_id=draft.company_id,
            draft=draft,
            path=row.path[:120],
            label=label(row.path)[:120],
            position=n,
            required=row.required,
            extracted_value=row.extracted_value,
            value=row.value,
            support=row.support,
            match_score=row.match_score,
            rule_cap=row.rule_cap,
            confidence=row.confidence,
            locator=row.locator,
            corrected=row.corrected,
            corrected_by_id=row.corrected_by_id,
            corrected_at=row.corrected_at,
            created_by_id=draft.updated_by_id,
            updated_by_id=draft.updated_by_id,
        )
        for n, row in enumerate(rows, start=1)
    )


def previous_fields(draft: Draft) -> dict[str, Previous]:
    return {
        f.path: Previous(
            f.extracted_value, f.value, f.support, f.locator, f.corrected, f.corrected_by_id, f.corrected_at
        )
        for f in ExtractionField.objects.filter(draft=draft)
    }


@dataclass(frozen=True, slots=True)
class GeneratedRecord:
    payload: dict[str, Any]
    checks: list[dict[str, Any]]


def generate(
    run: ExtractionRun,
    records: list[GeneratedRecord],
    *,
    evidence: Evidence | None,
    green: int,
    amber: int,
    group_id: UUID,
) -> list[Draft]:
    """Create the run's drafts (inside the run's result transaction)."""
    supersede_older(run)
    team_id = Document.objects.values_list("business_team_id", flat=True).get(pk=run.document_id)
    drafts: list[Draft] = []
    for n, record in enumerate(records, start=1):
        a = assess(
            schema_name=run.schema_name,
            payload=record.payload,
            engine=Engine(run.engine),
            reader_checks=record.checks,
            classification_confidence=float(run.classification_confidence or 0),
            company_id=run.company_id,
            group_id=group_id,
            green=green,
            amber=amber,
            evidence=evidence,
            run_id=run.pk,
        )
        draft = Draft(
            company_id=run.company_id,
            run=run,
            document_id=run.document_id,
            version_id=run.version_id,
            record_no=n,
            doc_type=run.doc_type,
            schema_name=run.schema_name,
            engine=run.engine,
            reader=run.reader,
            extracted_payload=a.payload,
            reader_checks=record.checks,
            classification_confidence=Decimal(str(run.classification_confidence or 0)),
            status=DraftStatus.READY_FOR_REVIEW,
            business_team_id=team_id,
        )
        apply(draft, a)
        ownership.settle(draft, group_id=group_id)
        draft.save()
        write_fields(draft, a.fields, replace=False)
        audit.record(
            action="AI_DRAFT_CREATED",
            entity_type="ai.draft",
            entity_id=str(draft.pk),
            changes={
                "run": str(run.pk),
                "confidence": a.confidence,
                "band": a.band.value,
                "engine": run.engine,
            },
            company_id=run.company_id,
            group_id=group_id,
        )
        drafts.append(draft)
    ownership.settle_document(run.document_id)
    return drafts


def supersede_older(run: ExtractionRun) -> int:
    """Open drafts of earlier runs of the same document are replaced by this run's drafts. A draft
    already waiting for approval has its request cancelled (the approvers are told by the engine)."""
    from fortunex.platform.approvals import services as approvals

    older = Draft.objects.select_for_update().filter(
        Q(document_id=run.document_id) & ~Q(run_id=run.pk), status__in=list(OPEN_DRAFT_STATUSES)
    )
    count = 0
    for draft in older:
        if draft.status == DraftStatus.PENDING_APPROVAL:
            approvals.cancel_for_subject(
                "ai.draft", draft.pk, reason="A newer version of the document was received."
            )
        draft.status = DraftStatus.SUPERSEDED
        draft.status_reason = "A newer reading of the document replaced this draft."
        draft.save(update_fields=["status", "status_reason"])
        count += 1
    return count
