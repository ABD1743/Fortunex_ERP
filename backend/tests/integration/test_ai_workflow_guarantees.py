"""What the AI workflow promises Management, each against PostgreSQL: one PO is booked once, the AI
never supplies a value that is not in the document, nothing is saved before approval, failed work is
retried and then given up, every step is audited, and no company sees another's documents."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from fortunex.modules.masters import services as masters
from fortunex.modules.masters.domain.rules import PartyStatus
from fortunex.modules.masters.models import Currency, Party
from fortunex.platform.ai import drafts as generator
from fortunex.platform.ai import gateway, review, worker
from fortunex.platform.ai.domain.rules import MAX_ATTEMPTS, Band, DraftStatus, RunStatus
from fortunex.platform.ai.models import Draft, ExtractionField, ExtractionRun
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.approvals.services import MakerCannotApprove
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.documents import pipeline
from fortunex.platform.documents.domain.rules import MAX_ATTEMPTS as MAX_JOB_ATTEMPTS
from fortunex.platform.documents.domain.rules import JobStatus, VersionStatus
from fortunex.platform.documents.models import Document, DocumentJob
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.shared_kernel.application.context import use_context
from fortunex.shared_kernel.domain.errors import ConcurrencyConflict, NotFound, ValidationFailed
from tests.integration.access_support import DRAFTS, allow
from tests.integration.approvals_support import ctx, decide
from tests.integration.test_ai_platform import (
    ORDER_CSV,
    allow_ai,
    as_reviewer,
    draft_of,
    masters_data,
    model,
    order_policy,
    run_ai,
    target,
)
from tests.integration.test_documents import PO_LINES, make_pdf, only_version, process, store, types, upload

__all__ = ["allow_ai", "masters_data", "model", "order_policy", "store", "target", "types"]

pytestmark = pytest.mark.postgres


def read_order(tenant, name: str, content: bytes) -> Draft:
    version = only_version(upload(tenant, (name, content), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    return draft_of(version)


def outcomes(draft: Draft) -> dict[str, str]:
    return {r["code"]: r["outcome"] for r in draft.rule_results}


def approve(tenant, people, draft: Draft) -> Draft:
    with as_reviewer(tenant):
        sent = review.submit(draft.pk, draft.row_version)
    request = ApprovalRequest.objects.get(pk=sent.approval_request_id)
    decide(tenant, people["bh"], request, Decision.APPROVE)
    return Draft.objects.get(pk=draft.pk)


# --- one PO, one order -----------------------------------------------------------------------------
def test_a_saved_po_cannot_be_saved_again_from_another_file(
    tenant, store, types, masters_data, target, order_policy, people
):
    approve(tenant, people, read_order(tenant, "orders.csv", ORDER_CSV))
    assert len(target.saved) == 1

    again = read_order(tenant, "resent.csv", ORDER_CSV.replace(b"PO-77", b"po 77") + b"\n")
    assert outcomes(again)["ORD-ALREADY-ORDERED"] == "ERROR"
    assert again.blocking
    assert any("saved as SO-0001" in r["message"] for r in again.rule_results)
    with as_reviewer(tenant), pytest.raises(review.RuleBlocked):
        review.submit(again.pk, again.row_version)
    assert len(target.saved) == 1


def test_reading_a_saved_document_again_does_not_allow_a_second_order(
    tenant, store, types, masters_data, target, order_policy, people
):
    saved = approve(tenant, people, read_order(tenant, "orders.csv", ORDER_CSV))
    with as_reviewer(tenant):
        worker.request_run(saved.version_id)
    run_ai()
    second = Draft.objects.get(version=saved.version_id, status=DraftStatus.READY_FOR_REVIEW)
    saved.refresh_from_db()
    assert saved.status == DraftStatus.SAVED  # the saved draft is history; it is not superseded
    assert second.blocking
    assert outcomes(second)["ORD-ALREADY-ORDERED"] == "ERROR"


def test_two_open_copies_are_a_warning_and_only_one_can_be_sent(
    tenant, store, types, masters_data, target, order_policy, monkeypatch
):
    first = read_order(tenant, "orders.csv", ORDER_CSV)
    second = read_order(tenant, "resent.csv", ORDER_CSV + b"\n")
    assert outcomes(second)["ORD-DUPLICATE-PO"] == "WARNING"
    assert not second.blocking  # a person decides which copy to send
    with as_reviewer(tenant):
        review.submit(first.pk, first.row_version)
        # the second draft was judged before the first was sent: it is judged again when it is sent
        with pytest.raises(review.RuleBlocked) as blocked:
            review.submit(second.pk, second.row_version)
        assert "waiting for approval" in str(blocked.value.details)
        # and if both are sent at the same moment, the database refuses the second
        monkeypatch.setattr(generator, "_duplicates", lambda *a, **k: [])
        with pytest.raises(review.OrderAlreadySent):
            review.submit(second.pk, second.row_version)
    second.refresh_from_db()
    assert second.status == DraftStatus.READY_FOR_REVIEW
    assert ApprovalRequest.objects.count() == 1


def test_the_database_itself_holds_one_committed_draft_per_order(
    tenant, store, types, masters_data, target, order_policy, people
):
    saved = approve(tenant, people, read_order(tenant, "orders.csv", ORDER_CSV))
    other = read_order(tenant, "resent.csv", ORDER_CSV + b"\n")
    assert saved.dedupe_key == other.dedupe_key != ""
    with pytest.raises(IntegrityError, match="ai_draft_order_uq"), transaction.atomic():
        Draft.objects.filter(pk=other.pk).update(
            status=DraftStatus.SAVED,
            saved_subject_id=other.pk,
            target_subject_type="test.sale_order",
            decided_at=timezone.now(),
        )


def test_a_proforma_and_its_po_are_flagged_as_one_order(tenant, store, types, masters_data):
    read_order(tenant, "pi.csv", ORDER_CSV.replace(b"PO-77", b"MV27CL989FOT-4"))
    po = read_order(tenant, "po.csv", ORDER_CSV.replace(b"PO-77", b"MV27CL989FOT/1"))
    assert outcomes(po)["ORD-SAME-ORDER"] == "WARNING"
    assert po.band != Band.GREEN
    other = read_order(
        tenant, "po2.csv", ORDER_CSV.replace(b"PO-77", b"MV27CL989FOT/2").replace(b",S,100,", b",S,101,")
    )
    assert "ORD-SAME-ORDER" not in outcomes(other)  # another delivery: other pieces


def test_a_rejected_copy_frees_the_order(tenant, store, types, masters_data, target, order_policy):
    first = read_order(tenant, "orders.csv", ORDER_CSV)
    second = read_order(tenant, "resent.csv", ORDER_CSV + b"\n")
    with as_reviewer(tenant):
        review.reject(first.pk, first.row_version, "The second copy is the right one")
        fresh = review.recheck(second.pk, second.row_version)
        assert outcomes(fresh) == {}
        assert fresh.band == Band.GREEN
        assert review.submit(fresh.pk, fresh.row_version).status == DraftStatus.PENDING_APPROVAL


# --- the AI never supplies values ------------------------------------------------------------------
def read_with_model(tenant) -> Draft:
    version = only_version(upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES))))
    process()
    run_ai()
    return draft_of(version)


def test_a_price_the_ai_made_up_is_blocked_until_a_person_decides(
    tenant, store, types, masters_data, model, target, order_policy
):
    model.answer["records"][0]["lines"][0]["unit_price"] = 4.99  # the document says 4.25
    draft = read_with_model(tenant)
    assert draft.blocking
    found = [r for r in draft.rule_results if r["code"] == "ORD-NOT-IN-DOCUMENT"]
    assert [r["paths"] for r in found] == [["lines.L001.unit_price"]]
    with as_reviewer(tenant):
        with pytest.raises(review.RuleBlocked):
            review.submit(draft.pk, draft.row_version)
        fixed = review.correct(
            draft.pk, draft.row_version, [review.Change("replace", "lines.L001.unit_price", 4.25)]
        )
        assert "ORD-NOT-IN-DOCUMENT" not in outcomes(fixed)
        assert review.submit(fixed.pk, fixed.row_version).status == DraftStatus.PENDING_APPROVAL


def test_a_person_can_confirm_a_value_the_verifier_did_not_find(tenant, store, types, masters_data, model):
    model.answer["records"][0]["lines"][0]["color_name"] = "Navy Blue"
    draft = read_with_model(tenant)
    assert outcomes(draft)["ORD-NOT-IN-DOCUMENT"] == "ERROR"
    with as_reviewer(tenant):
        ok = review.correct(draft.pk, draft.row_version, [review.Change("confirm", "lines.L001.color_name")])
        with pytest.raises(ValidationFailed):
            review.correct(ok.pk, ok.row_version, [review.Change("confirm", "season")])  # empty
    assert not ok.blocking, ok.rule_results
    assert ok.correction_count == 0  # right as read: not a correction when accuracy is measured
    field = ExtractionField.objects.get(draft=draft, path="lines.L001.color_name")
    assert (field.value, field.extracted_value, field.corrected) == ("Navy Blue", "Navy Blue", True)
    assert field.corrected_by_id == tenant["user"].pk
    entry = AuditLog.objects.get(entity_id=str(draft.pk), action="AI_DRAFT_CORRECTED")
    assert entry.changes == {"confirmed": {"lines.L001.color_name": "Navy Blue"}}


def test_confirming_a_value_does_not_clear_a_readers_error(tenant, store, types, masters_data):
    draft = read_order(tenant, "orders.csv", ORDER_CSV.replace(b",L,50,6.00,", b",L,50,,"))
    Draft.objects.filter(pk=draft.pk).update(
        reader_checks=[{"code": "PO_TOTAL", "severity": "ERROR", "message": "Totals differ", "path": "lines"}]
    )
    draft.refresh_from_db()
    with as_reviewer(tenant):
        after = review.correct(draft.pk, draft.row_version, [review.Change("confirm", "lines.L001.sizes.M")])
    assert outcomes(after)["ORD-READER-CHECKS"] == "ERROR"


def test_a_missing_price_stays_missing(tenant, store, types, masters_data, target, order_policy):
    draft = read_order(tenant, "orders.csv", ORDER_CSV.replace(b",L,50,6.00,", b",L,50,,"))
    line = next(ln for ln in draft.payload["lines"] if ln["style"] == "FX-200")
    assert line["unit_price"] is None
    assert outcomes(draft)["ORD-PRICE"] == "ERROR"
    with as_reviewer(tenant), pytest.raises(review.RuleBlocked):
        review.submit(draft.pk, draft.row_version)


# --- review against today's data -------------------------------------------------------------------
def test_recheck_sees_a_buyer_created_after_the_document_was_read(tenant, store, types):
    allow(tenant["user"], *DRAFTS)
    Currency.objects.filter(code="USD").update(is_active=True)
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    assert draft.blocking
    with as_reviewer(tenant):
        party = masters.create_party(
            masters.PartyInput(code="FALA", name="Falabella", roles=["CUSTOMER"], country_code="CL")
        )
    Party.objects.filter(pk=party.pk).update(status=PartyStatus.ACTIVE)
    with as_reviewer(tenant):
        fresh = review.recheck(draft.pk, draft.row_version)
        with pytest.raises(ConcurrencyConflict):
            review.recheck(draft.pk, draft.row_version)
    assert not fresh.blocking
    assert fresh.payload == draft.payload  # judged again, not read again
    order = ["po_number", "buyer_name", "ship_date", "currency", "lines.L001.style"]
    paths = review.fields_of(fresh).values_list("path", flat=True)
    assert [p for p in paths if p in order] == order  # jsonb keeps no key order; the screen does
    assert fresh.dedupe_key.startswith(f"party:{party.pk}|")
    assert AuditLog.objects.filter(entity_id=str(draft.pk), action="AI_DRAFT_RECHECKED").count() == 1


def test_submit_judges_the_draft_again(tenant, store, types, masters_data, target, order_policy):
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    Party.objects.filter(pk=masters_data.pk).update(status=PartyStatus.BLOCKED)
    with as_reviewer(tenant), pytest.raises(review.RuleBlocked) as blocked:
        review.submit(draft.pk, draft.row_version)
    assert "not in master data" in str(blocked.value.details)
    assert not ApprovalRequest.objects.exists()


# --- approval --------------------------------------------------------------------------------------
def test_the_reviewer_cannot_approve_their_own_draft(
    tenant, store, types, masters_data, target, people, dhaka
):
    from fortunex.platform.approvals.policies import PolicySpec, create_policy
    from tests.integration.approvals_support import user_step

    create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="AI_TEST_ORDER",
            name="Order",
            doc_type="AI_TEST_ORDER",
            calendar_location_id=dhaka.pk,
            steps=[user_step(1, people["bh"])],
        ),
    )
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    with as_reviewer(tenant):
        sent = review.submit(draft.pk, draft.row_version)
    request = ApprovalRequest.objects.get(pk=sent.approval_request_id)
    with pytest.raises(MakerCannotApprove):
        decide(tenant, tenant["user"], request, Decision.APPROVE)
    assert target.saved == []


def test_a_failed_erp_save_leaves_nothing_behind_and_can_be_approved_again(
    tenant, store, types, masters_data, target, order_policy, people, monkeypatch
):
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    with as_reviewer(tenant):
        sent = review.submit(draft.pk, draft.row_version)
    request = ApprovalRequest.objects.get(pk=sent.approval_request_id)

    def broken(*args, **kwargs):
        raise RuntimeError("the module could not save")

    with monkeypatch.context() as m:
        m.setattr(target, "save", broken)
        with pytest.raises(RuntimeError):
            decide(tenant, people["bh"], request, Decision.APPROVE)
    request.refresh_from_db()
    draft.refresh_from_db()
    assert (request.status, draft.status) == ("PENDING", DraftStatus.PENDING_APPROVAL)
    decide(tenant, people["bh"], request, Decision.APPROVE)
    draft.refresh_from_db()
    assert draft.status == DraftStatus.SAVED
    assert len(target.saved) == 1


# --- failure and retry -----------------------------------------------------------------------------
def test_a_failed_read_is_retried_into_one_draft(tenant, store, types, masters_data, model):
    answer, model.answer = model.answer, gateway.AiTemporaryError("503 from provider")
    version = only_version(upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES))))
    process()
    assert run_ai().retried == 1
    assert run_ai().done == 0  # not due yet: back-off
    model.answer = answer
    ExtractionRun.objects.filter(version=version).update(next_attempt_at=timezone.now())
    assert run_ai().done == 1
    assert Draft.objects.filter(version=version).count() == 1
    assert run_ai().done == 0


def test_a_run_whose_worker_keeps_dying_is_given_up(tenant, store, types, masters_data):
    """A file that kills the worker must not be taken again and again, with every other run behind it."""
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        claimed = worker._claim(timezone.now())
        assert claimed is not None
        assert claimed.attempts == attempt
        ExtractionRun.objects.update(lease_until=timezone.now() - timedelta(minutes=1))  # it died
    assert worker._claim(timezone.now()) is None
    run = ExtractionRun.objects.get(version=version)
    assert (run.status, run.error_code) == (RunStatus.FAILED, "worker_stopped")
    with as_reviewer(tenant):
        worker.request_run(version.pk)  # a person can still ask for it again
    assert run_ai().done == 1
    assert Draft.objects.filter(version=version).count() == 1


def test_a_document_whose_worker_keeps_dying_is_given_up(tenant, store, types):
    version = only_version(upload(tenant, ("po.pdf", make_pdf(*PO_LINES))))
    for _ in range(MAX_JOB_ATTEMPTS):
        assert pipeline._claim(timezone.now()) is not None
        DocumentJob.objects.update(lease_until=timezone.now() - timedelta(minutes=1))
    assert pipeline._claim(timezone.now()) is None
    version.refresh_from_db()
    assert version.status == VersionStatus.FAILED
    assert DocumentJob.objects.get().status == JobStatus.FAILED
    pipeline.retry_version(version)
    process()
    version.refresh_from_db()
    assert version.status == VersionStatus.READY


def test_repeating_everything_makes_no_second_record(tenant, store, types, masters_data):
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    again = upload(tenant, ("orders copy.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL")
    assert again.duplicate_count == 1
    for _ in range(2):
        process()
        run_ai()
        with as_reviewer(tenant):
            assert worker.request_run(draft.version_id).pk == worker.request_run(draft.version_id).pk
        run_ai()
    assert Document.objects.count() == 1
    assert Draft.objects.filter(status=DraftStatus.READY_FOR_REVIEW).count() == 1


# --- audit -----------------------------------------------------------------------------------------
def test_every_step_is_in_the_audit_log_with_its_actor(
    tenant, store, types, masters_data, target, order_policy, people
):
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    with as_reviewer(tenant):
        draft = review.correct(draft.pk, draft.row_version, [review.Change("replace", "season", "SS27")])
    approve(tenant, people, draft)
    rows = AuditLog.objects.filter(entity_id=str(draft.pk), entity_type="ai.draft").order_by("seq")
    steps = [(r.action, r.channel, r.actor_user_id) for r in rows if r.action.startswith("AI_")]
    maker, approver = tenant["user"].pk, people["bh"].pk
    assert steps == [
        ("AI_DRAFT_CREATED", "job", None),  # no person: the AI worker
        ("AI_DRAFT_CORRECTED", "api", maker),
        ("AI_DRAFT_SUBMITTED", "api", maker),
        ("AI_DRAFT_SAVED", "api", approver),
    ]
    corrected = rows.get(action="AI_DRAFT_CORRECTED")
    assert corrected.changes["season"] == ["", "SS27"]
    assert all(r.company_id == tenant["fx"].pk for r in rows)


# --- companies -------------------------------------------------------------------------------------
def test_another_company_sees_and_changes_nothing(tenant, store, types, masters_data, api, allow_ai):
    draft = read_order(tenant, "orders.csv", ORDER_CSV)
    stranger = User.objects.create_user(
        email="dubai@fortunex.example", display_name="Dubai", group=tenant["group"]
    )
    UserCompanyAccess.objects.create(user=stranger, company=tenant["ig"], is_default=True)
    client = api(stranger)  # holds every ai.* permission, in company IG

    for path in ("/api/v1/ai/drafts", "/api/v1/ai/runs", "/api/v1/documents/"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.json()["count"] == 0, path
    base = f"/api/v1/ai/drafts/{draft.pk}"
    body = {"row_version": draft.row_version}
    change = {"op": "replace", "path": "season", "value": "X"}
    assert client.get(base).status_code == 404
    assert client.patch(base, {**body, "changes": [change]}, format="json").status_code == 404
    for action in ("submit", "recheck", "reject"):
        sent = client.post(f"{base}/{action}", {**body, "reason": "not mine"}, format="json")
        assert sent.status_code == 404, action
    assert client.post(f"/api/v1/ai/versions/{draft.version_id}/extract").status_code == 404
    header = {"HTTP_X_COMPANY_ID": str(tenant["fx"].pk)}
    assert client.get("/api/v1/ai/drafts", **header).status_code == 403
    draft.refresh_from_db()
    assert draft.status == DraftStatus.READY_FOR_REVIEW


def test_the_same_po_in_two_companies_is_two_orders(tenant, store, types, masters_data):
    """A duplicate in another company is neither blocked nor mentioned (it would leak that it exists)."""
    read_order(tenant, "orders.csv", ORDER_CSV)
    UserCompanyAccess.objects.create(user=tenant["user"], company=tenant["ig"])
    from fortunex.platform.documents import intake
    from tests.integration.test_documents import files

    ig = replace(
        ctx(tenant, tenant["user"]), company_ids=(tenant["ig"].pk,), active_company_id=tenant["ig"].pk
    )
    with use_context(ig):
        batch = intake.receive_upload(ig, files(("orders.csv", ORDER_CSV)), doc_type="SALES_ORDER_EXCEL")
    process()
    run_ai()
    other = draft_of(only_version(batch))
    assert other.company_id == tenant["ig"].pk
    assert outcomes(other) == {}
    with use_context(ctx(tenant, tenant["user"])), pytest.raises(NotFound):
        review.get_draft(other.pk)


#: Tables with a company or group column that are not under row-level security, and why.
NOT_UNDER_RLS = {
    "adm.user": "read before the caller's companies are known (sign-in); the API shows only your own row",
    "adm.user_company_access": "it is what the caller's companies are read from",
}
RLS_TABLES = """
SELECT n.nspname || '.' || c.relname, c.relrowsecurity,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition
   AND n.nspname IN ('core','adm','pd','mer','src','qa','com','fin','hr','rpt','ai','doc','audit')
   AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid AND NOT a.attisdropped
                AND a.attname IN ('company_id', 'group_id'))
 ORDER BY 1
"""


def test_every_business_table_is_under_row_level_security(db):
    """A module that adds a company table without a policy fails here, not in production."""
    with connection.cursor() as c:
        c.execute(RLS_TABLES)
        rows = c.fetchall()
    assert len(rows) > 20
    assert {name for name, enabled, _ in rows if not enabled} == set(NOT_UNDER_RLS)
    # enabled without a policy: the API role sees no row at all (only the mailbox poller, as owner)
    assert {name for name, enabled, policies in rows if enabled and not policies} == {"core.document_mailbox"}
