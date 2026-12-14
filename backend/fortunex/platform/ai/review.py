"""Human Review Layer (AI-native §3.1 ⑦–⑩, §5).

* ``correct``: a reviewer changes fields (``replace``), confirms values the engine could not find in
  the document (``confirm``), adds or removes order lines. The change is kept per field (who, when,
  what the engine had read), and the draft is assessed again.
* ``recheck``: the same draft against today's master data, rules and other drafts (the buyer has been
  created since, the other copy was rejected).
* ``submit``: the reviewer sends a clean draft (no error-level issue) for approval. It is assessed
  again first: what was true when the document was read may not be now. The approval engine runs the
  SOP policy of the draft target (for example ``SALE_ORDER``).
* ``reject``: the reviewer discards a draft, with a reason. Nothing reaches the ERP.
* ``DraftApprovalHandler``: the approval engine calls it inside the **human** decision. Approved →
  the draft target saves the record through its module service (ERP save). Rejected → REJECTED.
  Returned or cancelled → back to review.

There is no other path into a business table.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from fortunex.docintel.evidence import is_empty
from fortunex.docintel.model import line_key
from fortunex.docintel.schemas import DERIVED_FIELDS, matches
from fortunex.platform.ai import drafts as generator
from fortunex.platform.ai import ownership, policies
from fortunex.platform.ai.domain.rules import (
    MAX_REASON,
    SUBJECT_TYPE,
    ChangeOp,
    DraftStatus,
    Engine,
    check_draft_transition,
)
from fortunex.platform.ai.models import Draft, ExtractionField
from fortunex.platform.ai.permissions import REVIEW_PERMISSIONS, VIEW_DRAFTS
from fortunex.platform.ai.targets import target_for
from fortunex.platform.approvals import selectors as approval_selectors
from fortunex.platform.approvals import services as approvals
from fortunex.platform.approvals.domain.rules import RequestStatus
from fortunex.platform.approvals.registry import register_subject_handler
from fortunex.platform.audit import writer as audit
from fortunex.platform.documents.events import DocumentTeamChanged
from fortunex.platform.documents.visibility import register_document_reader
from fortunex.platform.rules.engine import Outcome
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.application.events import subscribe
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    AuthenticationRequired,
    BusinessRuleViolation,
    ConcurrencyConflict,
    NotFound,
    ValidationFailed,
)
from fortunex.shared_kernel.infrastructure.scoping import in_scope, scope_filter

if TYPE_CHECKING:
    from fortunex.platform.approvals.models import ApprovalRequest

AMOUNT_TOLERANCE = 0.05
MAX_CHANGES = 200
_LINE_PATH = re.compile(r"^lines\.(L\d{3,4})$")
_FIELD_PATH = re.compile(r"^(?:[a-z_]+|lines\.L\d{3,4}\.[a-z_]+|lines\.L\d{3,4}\.sizes\.[^.]{1,20})$")
LINE_FIELDS = frozenset(
    {
        "style",
        "color_name",
        "color_code",
        "description",
        "unit_price",
        "pack_size",
        "cartons",
        "carton_price",
        "amount",
    }
)


class DraftNotReviewable(BusinessRuleViolation):
    code = "draft_not_reviewable"
    default_message = "This draft is no longer open for review."


class RuleBlocked(BusinessRuleViolation):
    code = "rule_blocked"
    default_message = "The draft has errors. Correct the fields marked red before sending it for approval."


class OrderAlreadySent(BusinessRuleViolation):
    code = "order_already_sent"
    default_message = (
        "This PO of this buyer is already saved or waiting for approval. Reject this draft, or change "
        "the saved order."
    )


class NoSaveTarget(BusinessRuleViolation):
    code = "no_save_target"
    default_message = (
        "Drafts of this type cannot be saved into the ERP yet: the module that owns the record is not "
        "installed. Review and correct it, or reject it."
    )


# --- reading -----------------------------------------------------------------------------------------
def _ctx() -> RequestContext:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    return ctx


def _to_decide(ctx: RequestContext) -> QuerySet[Draft]:
    """Drafts the person decides or decided on: they may always open what they approve."""
    if ctx.user_id is None:
        return Draft.objects.none()
    return Draft.objects.filter(
        company_id__in=ctx.company_ids,
        pk__in=approval_selectors.subjects_of_approver(ctx.user_id, SUBJECT_TYPE),
    )


def visible_drafts(ctx: RequestContext) -> QuerySet[Draft]:
    return Draft.objects.filter(
        scope_filter(Draft, VIEW_DRAFTS, ctx) | Q(pk__in=_to_decide(ctx).values("pk")),
        company_id__in=ctx.company_ids,
    )


def can_review(draft: Draft) -> bool:
    """Judged in the draft's own company and team, whatever company is selected on screen."""
    permission = REVIEW_PERMISSIONS.get(draft.doc_type)
    return permission is not None and in_scope(draft, permission, _ctx())


def drafts(
    *, status: str = "", doc_type: str = "", band: str = "", q: str = "", document_id: UUID | None = None
) -> QuerySet[Draft]:
    ctx = _ctx()
    rows = visible_drafts(ctx)
    if ctx.active_company_id:
        rows = rows.filter(company_id=ctx.active_company_id)
    if status:
        rows = rows.filter(status__in=[s for s in status.split(",") if s in DraftStatus.__members__])
    if doc_type:
        rows = rows.filter(doc_type=doc_type)
    if band:
        rows = rows.filter(band=band)
    if document_id:
        rows = rows.filter(document_id=document_id)
    if q.strip():
        text = q.strip()[:100]
        rows = rows.filter(Q(reference__icontains=text) | Q(title__icontains=text))
    return rows.select_related("version", "business_team", "submitted_by", "reviewed_by").order_by(
        "-created_at"
    )


def _load(draft_id: UUID) -> Draft:
    """The draft after a change the person was allowed to make. Not judged again: correcting the
    buyer can hand the draft to the team that serves the right one."""
    return Draft.objects.select_related(
        "version", "run", "run__document", "run__version", "business_team", "submitted_by", "reviewed_by"
    ).get(pk=draft_id)


def get_draft(draft_id: UUID) -> Draft:
    if not visible_drafts(_ctx()).filter(pk=draft_id).exists():
        raise NotFound("Draft not found.")
    return _load(draft_id)


def fields_of(draft: Draft) -> QuerySet[ExtractionField]:
    return ExtractionField.objects.filter(draft=draft).select_related("corrected_by").order_by("position")


def _locked(draft_id: UUID, row_version: int) -> Draft:
    ctx = _ctx()
    draft = Draft.objects.select_for_update().filter(pk=draft_id).first()
    if draft is None or not visible_drafts(ctx).filter(pk=draft_id).exists():
        raise NotFound("Draft not found.")
    if not can_review(draft):
        raise AccessDenied()
    if draft.row_version != row_version:
        raise ConcurrencyConflict()
    return draft


# --- corrections -------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Change:
    op: str
    path: str
    value: Any = None


def _find_line(payload: dict[str, Any], key: str) -> dict[str, Any]:
    for line in payload.get("lines") or []:
        if isinstance(line, dict) and line.get("key") == key:
            return line
    raise ValidationFailed(details={"changes": [f"There is no line {key}."]})


def _scalar(value: Any, path: str) -> Any:
    if value is None or (isinstance(value, str | int | float) and not isinstance(value, bool)):
        if isinstance(value, str) and len(value) > 300:
            raise ValidationFailed(details={path: ["At most 300 characters."]})
        return value
    raise ValidationFailed(details={path: ["Enter text or a number."]})


def _quantity(line: dict[str, Any]) -> float:
    return sum(
        v
        for v in (line.get("sizes") or {}).values()
        if isinstance(v, int | float) and not isinstance(v, bool)
    )


def _line_amount(line: dict[str, Any]) -> float | None:
    price = line.get("unit_price")
    if not isinstance(price, int | float) or isinstance(price, bool):
        return None
    return round(_quantity(line) * price, 2)


def _amount_consistent(line: dict[str, Any]) -> bool:
    """True for a priced piece line whose amount is quantity × price (pack lines are priced per
    carton and keep the printed amount)."""
    amount, expected = line.get("amount"), _line_amount(line)
    if line.get("pack_size") or expected is None:
        return False
    return amount is None or (isinstance(amount, int | float) and abs(amount - expected) <= AMOUNT_TOLERANCE)


def apply_changes(
    schema_name: str, payload: dict[str, Any], changes: list[Change]
) -> tuple[dict[str, Any], set[str]]:
    """Return the changed payload and the field paths a person set. Structural errors (unknown
    path, derived field) are refused here; value errors are left to the validation engine so the
    reviewer sees them on the field."""
    if not changes:
        raise ValidationFailed(details={"changes": ["Nothing to change."]})
    if len(changes) > MAX_CHANGES:
        raise ValidationFailed(details={"changes": [f"At most {MAX_CHANGES} changes at a time."]})
    out = copy.deepcopy(payload)
    touched: set[str] = set()
    derived = DERIVED_FIELDS.get(schema_name, frozenset())
    for change in changes:
        if change.op == ChangeOp.REPLACE:
            path = change.path
            if not _FIELD_PATH.match(path) or path == "lines" or path.endswith(".key"):
                raise ValidationFailed(details={"changes": [f"'{path}' is not a field that can be changed."]})
            if any(matches(p, path) for p in derived):
                raise ValidationFailed(details={"changes": [f"'{path}' is computed from the other fields."]})
            value = _scalar(change.value, path)
            parts = path.split(".")
            if len(parts) == 1:
                if parts[0] not in out:
                    raise ValidationFailed(details={"changes": [f"'{path}' is not a field of this draft."]})
                out[parts[0]] = value
            else:
                line = _find_line(out, parts[1])
                consistent = _amount_consistent(line)
                if parts[2] == "sizes":
                    sizes = line.setdefault("sizes", {})
                    if value is None or value == "":
                        sizes.pop(parts[3], None)
                    else:
                        sizes[parts[3]] = value
                elif parts[2] in LINE_FIELDS:
                    line[parts[2]] = value
                else:
                    raise ValidationFailed(details={"changes": [f"'{path}' is not a field of a line."]})
                if consistent and parts[2] in ("sizes", "unit_price"):
                    # The amount agreed with quantity × price: keep it agreeing. An amount that never
                    # agreed (a printing error) is left for the reviewer and the line-amount rule.
                    line["amount"] = _line_amount(line)
                    touched.add(f"lines.{parts[1]}.amount")
            touched.add(path)
        elif change.op == ChangeOp.ADD_LINE:
            if not isinstance(change.value, dict):
                raise ValidationFailed(details={"changes": ["A new line needs at least a style and sizes."]})
            lines = out.setdefault("lines", [])
            numbers = [int(str(ln.get("key", "L0"))[1:] or 0) for ln in lines if isinstance(ln, dict)]
            key = line_key((max(numbers) if numbers else 0) + 1)
            new: dict[str, Any] = {
                "key": key,
                "style": "",
                "color_name": "",
                "color_code": "",
                "description": "",
                "sizes": {},
            }
            for name, value in change.value.items():
                if name == "sizes" and isinstance(value, dict):
                    new["sizes"] = {
                        str(k)[:20]: _scalar(v, f"lines.{key}.sizes.{k}") for k, v in value.items()
                    }
                elif name in LINE_FIELDS:
                    new[name] = _scalar(value, f"lines.{key}.{name}")
            new.setdefault("unit_price", None)
            new.setdefault("amount", None)
            lines.append(new)
            touched |= {f"lines.{key}.{n}" for n in new if n not in ("key", "sizes")}
            touched |= {f"lines.{key}.sizes.{s}" for s in new["sizes"]}
        elif change.op == ChangeOp.REMOVE_LINE:
            m = _LINE_PATH.match(change.path)
            if not m:
                raise ValidationFailed(details={"changes": [f"'{change.path}' is not a line."]})
            _find_line(out, m[1])
            out["lines"] = [
                ln for ln in out.get("lines", []) if not (isinstance(ln, dict) and ln.get("key") == m[1])
            ]
            touched.add(change.path)
        elif change.op == ChangeOp.CONFIRM:
            path = change.path
            if not _FIELD_PATH.match(path) or any(matches(p, path) for p in derived):
                raise ValidationFailed(details={"changes": [f"'{path}' is not a field to confirm."]})
            if is_empty(generator.value_at(out, path)):
                raise ValidationFailed(details={"changes": [f"'{path}' is empty: enter its value."]})
            touched.add(path)
        else:
            raise ValidationFailed(details={"changes": [f"Unknown operation '{change.op}'."]})
    return out, touched


def _assess(
    draft: Draft,
    payload: dict[str, Any],
    previous: dict[str, generator.Previous],
    corrected_paths: set[str] | None = None,
) -> generator.Assessment:
    thresholds = policies.thresholds(draft.company_id, draft.doc_type)
    return generator.assess(
        schema_name=draft.schema_name,
        payload=payload,
        engine=Engine(draft.engine),
        reader_checks=draft.reader_checks,
        classification_confidence=float(draft.classification_confidence),
        company_id=draft.company_id,
        group_id=draft.company.group_id,
        green=thresholds.green,
        amber=thresholds.amber,
        previous=previous,
        corrected_paths=corrected_paths or (),
        run_id=draft.run_id,
        draft_id=draft.pk,
    )


def _apply(draft: Draft, a: generator.Assessment) -> None:
    generator.apply(draft, a)
    ownership.settle(draft, group_id=draft.company.group_id)


def recheck(draft_id: UUID, row_version: int) -> Draft:
    """Judge the draft again as it is: master data, rules and other drafts may have changed."""
    with transaction.atomic():
        draft = _locked(draft_id, row_version)
        if draft.status != DraftStatus.READY_FOR_REVIEW:
            raise DraftNotReviewable()
        a = _assess(draft, draft.payload, generator.previous_fields(draft))
        was = {"band": draft.band, "blocking": draft.blocking}
        _apply(draft, a)
        draft.save()
        ownership.settle_document(draft.document_id)
        generator.write_fields(draft, a.fields, replace=True)
        audit.record(
            action="AI_DRAFT_RECHECKED",
            entity_type=SUBJECT_TYPE,
            entity_id=str(draft.pk),
            changes={k: [v, getattr(draft, k)] for k, v in was.items()},
            company_id=draft.company_id,
        )
    return _load(draft_id)


def correct(draft_id: UUID, row_version: int, changes: list[Change]) -> Draft:
    ctx = _ctx()
    with transaction.atomic():
        draft = _locked(draft_id, row_version)
        if draft.status != DraftStatus.READY_FOR_REVIEW:
            raise DraftNotReviewable()
        payload, touched = apply_changes(draft.schema_name, draft.payload, changes)
        previous = generator.previous_fields(draft)
        before = {path: p.value for path, p in previous.items()}
        removed_lines = {p for p in touched if _LINE_PATH.match(p)}
        set_paths = {p for p in touched if p not in removed_lines}
        now = timezone.now()
        a = _assess(
            draft,
            payload,
            {p: v for p, v in previous.items() if not any(p.startswith(r + ".") for r in removed_lines)},
            set_paths,
        )
        confirmed = {
            p for p in set_paths if p in before and generator.value_at(a.payload, p) == before[p]
        } & {c.path for c in changes if c.op == ChangeOp.CONFIRM}
        for row in a.fields:
            if row.path in set_paths:
                row.corrected, row.corrected_by_id, row.corrected_at = True, ctx.user_id, now
        _apply(draft, a)
        draft.correction_count += len(touched - confirmed)
        draft.reviewed_by_id, draft.reviewed_at = ctx.user_id, now
        draft.save()
        ownership.settle_document(draft.document_id)
        generator.write_fields(draft, a.fields, replace=True)
        audit.record(
            action="AI_DRAFT_CORRECTED",
            entity_type=SUBJECT_TYPE,
            entity_id=str(draft.pk),
            changes={
                p: [before.get(p), generator.value_at(a.payload, p)]
                for p in sorted(touched - confirmed)
                if not _LINE_PATH.match(p)
            }
            | {p: ["line", None] for p in sorted(removed_lines)}
            | ({"confirmed": {p: before[p] for p in sorted(confirmed)}} if confirmed else {}),
            company_id=draft.company_id,
        )
    return _load(draft_id)


# --- submit and reject -------------------------------------------------------------------------------
def submit(draft_id: UUID, row_version: int) -> Draft:
    ctx = _ctx()
    with transaction.atomic():
        draft = _locked(draft_id, row_version)
        if draft.status != DraftStatus.READY_FOR_REVIEW:
            raise DraftNotReviewable()
        if draft.blocking:
            raise RuleBlocked()
        target = target_for(draft.doc_type)
        if target is None:
            raise NoSaveTarget()
        a = _assess(draft, draft.payload, generator.previous_fields(draft))
        if a.blocking:
            errors = [i.message for i in a.issues]
            errors += [r.message for r in a.rule_results if r.outcome is Outcome.ERROR]
            raise RuleBlocked(
                "Something changed since this draft was checked. Check it again.",
                details={"draft": errors[:20]},
            )
        _apply(draft, a)
        generator.write_fields(draft, a.fields, replace=True)
        check_draft_transition(DraftStatus(draft.status), DraftStatus.PENDING_APPROVAL)
        request = approvals.submit(
            approvals.SubmitApproval(
                doc_type=target.approval_doc_type,
                subject_type=SUBJECT_TYPE,
                subject_id=draft.pk,
                subject_ref=draft.reference,
                company_id=draft.company_id,
                subject_title=f"{target.label} from {draft.title}"[:300],
                subject_path=f"/ai/drafts/{draft.pk}",
                attributes={
                    "doc_type": draft.doc_type,
                    "ai_band": draft.band,
                    "ai_confidence": int(draft.confidence),
                    "ai_engine": draft.engine,
                    # names the team whose Business Head approves
                    **({"business_team_id": str(draft.business_team_id)} if draft.business_team_id else {}),
                },
            )
        )
        now = timezone.now()
        draft.status = DraftStatus.PENDING_APPROVAL
        draft.status_reason = ""
        draft.submitted_by_id, draft.submitted_at = ctx.user_id, now
        draft.reviewed_by_id, draft.reviewed_at = ctx.user_id, now
        draft.approval_request_id = request.pk
        draft.target_subject_type = target.subject_type
        try:
            with transaction.atomic():
                draft.save()
        except IntegrityError as exc:  # someone sent the same order at this very moment
            if "ai_draft_order_uq" in str(exc):
                raise OrderAlreadySent() from exc
            raise
        audit.record(
            action="AI_DRAFT_SUBMITTED",
            entity_type=SUBJECT_TYPE,
            entity_id=str(draft.pk),
            changes={"approval_request": str(request.pk), "target": target.subject_type},
            company_id=draft.company_id,
        )
    return _load(draft_id)


def reject(draft_id: UUID, row_version: int, reason: str) -> Draft:
    text = " ".join((reason or "").split())[:MAX_REASON]
    if len(text) < 3:
        raise ValidationFailed(details={"reason": ["Say why the draft is rejected."]})
    with transaction.atomic():
        draft = _locked(draft_id, row_version)
        if draft.status != DraftStatus.READY_FOR_REVIEW:
            raise DraftNotReviewable()
        check_draft_transition(DraftStatus(draft.status), DraftStatus.REJECTED)
        ctx = _ctx()
        draft.status, draft.status_reason = DraftStatus.REJECTED, text
        draft.reviewed_by_id, draft.reviewed_at = ctx.user_id, timezone.now()
        draft.save()
        audit.record(
            action="AI_DRAFT_REJECTED",
            entity_type=SUBJECT_TYPE,
            entity_id=str(draft.pk),
            changes={"reason": text},
            company_id=draft.company_id,
        )
    return _load(draft_id)


# --- approval outcome: ERP save --------------------------------------------------------------------
class DraftApprovalHandler:
    def on_approval_completed(self, request: ApprovalRequest) -> None:
        draft = Draft.objects.select_for_update().get(pk=request.subject_id)
        if draft.status != DraftStatus.PENDING_APPROVAL or draft.approval_request_id != request.pk:
            return  # superseded or re-submitted meanwhile; nothing to apply
        now = timezone.now()
        if request.status == RequestStatus.APPROVED:
            target = target_for(draft.doc_type)
            if target is None or target.subject_type != draft.target_subject_type:
                raise NoSaveTarget("The module that saves this draft is no longer installed.")
            ctx = current_context()
            if ctx is None or ctx.user_id is None:
                raise AccessDenied("Only a person's approval decision can save a draft.")
            saved = target.save(draft, copy.deepcopy(draft.payload))
            draft.status = DraftStatus.SAVED
            draft.saved_subject_id, draft.saved_ref, draft.saved_path = (
                saved.subject_id,
                saved.ref[:60],
                saved.path[:300],
            )
            draft.status_reason = ""
            action = "AI_DRAFT_SAVED"
        elif request.status == RequestStatus.REJECTED:
            draft.status, draft.status_reason = DraftStatus.REJECTED, "Rejected in approval."
            action = "AI_DRAFT_REJECTED"
        else:  # RETURNED or CANCELLED: back to the reviewer
            draft.status = DraftStatus.READY_FOR_REVIEW
            draft.status_reason = "Returned for changes." if request.status == RequestStatus.RETURNED else ""
            draft.approval_request_id = None
            draft.submitted_by_id = draft.submitted_at = None
            action = "AI_DRAFT_RETURNED"
        draft.decided_at = now if draft.status in (DraftStatus.SAVED, DraftStatus.REJECTED) else None
        draft.save()
        audit.record(
            action=action,
            entity_type=SUBJECT_TYPE,
            entity_id=str(draft.pk),
            changes={
                "approval_request": str(request.pk),
                "saved_subject": str(draft.saved_subject_id) if draft.saved_subject_id else None,
            },
            company_id=draft.company_id,
        )


_handler = DraftApprovalHandler()


def install() -> None:
    register_subject_handler(SUBJECT_TYPE, _handler)
    register_document_reader("ai.draft", lambda ctx: _to_decide(ctx).values("document_id"))
    subscribe(DocumentTeamChanged, ownership.on_team_changed)
