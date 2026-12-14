"""AI Platform Core against PostgreSQL: Document → Classify → Extract → Validate → Draft → Human
review → Approval → ERP save. The model is a fake provider; nothing reaches the internet."""

from __future__ import annotations

import json
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from django.db import DatabaseError, connection, transaction

from fortunex.modules.masters import services as masters
from fortunex.modules.masters.domain.rules import PartyStatus
from fortunex.modules.masters.models import Currency, Party
from fortunex.platform.ai import gateway, review, worker
from fortunex.platform.ai.domain.rules import Band, DraftStatus, Engine, RunStatus
from fortunex.platform.ai.models import CompanySetting, Draft, ExtractionField, ExtractionRun, Invocation
from fortunex.platform.ai.targets import SavedRecord, register_draft_target, unregister_draft_target
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.approvals.policies import PolicySpec, create_policy
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.documents.models import Document
from fortunex.platform.documents.services import DocumentChange, update_document
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import BusinessRuleViolation
from tests.integration.access_support import DRAFTS, allow
from tests.integration.approvals_support import ctx, decide, user_step
from tests.integration.test_documents import PO_LINES, make_pdf, only_version, process, store, types, upload
from tests.unit.test_docintel_cencosud import pi as cencosud_pi

__all__ = ["store", "types"]  # fixtures used by these tests

pytestmark = pytest.mark.postgres

JOB = RequestContext(correlation_id="job-ai", channel="job")
ORDER_CSV = (
    b"PARTY,BUYER PO,STYLE_NAME,COLOR,SIZE,QUANTITY,COST PRICE,ORDER DATE,DELIVERY DATE,CURRENCY\n"
    b"Falabella,PO-77,FX-100,NAVY,S,100,4.50,2027-01-10,2027-03-01,USD\n"
    b"Falabella,PO-77,FX-100,NAVY,M,200,4.50,2027-01-10,2027-03-01,USD\n"
    b"Falabella,PO-77,FX-200,BLACK,L,50,6.00,2027-01-10,2027-03-01,USD\n"
)


INSERT_INVOCATION = (
    "INSERT INTO ai.invocation (id, created_at, updated_at, row_version, company_id, task, provider, model,"
    " input_tokens, output_tokens, cost_usd, latency_ms, outcome, error_code, input_sha256, output_sha256)"
    " VALUES (gen_random_uuid(), now(), now(), 1, %s, 't', 'p', 'm', 0, 0, 0, 0, 'OK', '',"
    " repeat('a', 64), '')"
)


# --- fixtures --------------------------------------------------------------------------------------
class OrderTarget:
    """Stands in for Merchandising's Sale Order: what an approved draft is saved into."""

    doc_types = ("SALES_ORDER_EXCEL", "BUYER_PO")
    subject_type = "test.sale_order"
    approval_doc_type = "AI_TEST_ORDER"
    label = "Test sale order"

    def __init__(self) -> None:
        self.saved: list[dict[str, Any]] = []

    def save(self, draft: Draft, payload: dict[str, Any]) -> SavedRecord:
        self.saved.append(payload)
        return SavedRecord(uuid4(), f"SO-{len(self.saved):04d}", "/merchandising/sale-orders/x")


@pytest.fixture
def target() -> Iterator[OrderTarget]:
    t = OrderTarget()
    register_draft_target(t)
    yield t
    unregister_draft_target(t)


@pytest.fixture
def order_policy(tenant, people, dhaka):
    return create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="AI_TEST_ORDER",
            name="Sale order from a buyer PO",
            doc_type="AI_TEST_ORDER",
            calendar_location_id=dhaka.pk,
            steps=[user_step(1, people["bh"])],
        ),
    )


@pytest.fixture
def masters_data(tenant):
    """Falabella is a live customer, USD an active currency, and the person reviews drafts."""
    allow(tenant["user"], *DRAFTS)
    Currency.objects.filter(code="USD").update(is_active=True)
    with use_context(ctx(tenant, tenant["user"])):
        party = masters.create_party(
            masters.PartyInput(code="FALA", name="Falabella", roles=["CUSTOMER"], country_code="CL")
        )
    Party.objects.filter(pk=party.pk).update(status=PartyStatus.ACTIVE)
    return party


class FakeModel:
    name = "fake"
    model = "fake-model-1"

    def __init__(self, answer: dict[str, Any] | Exception) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def generate(self, prompt: str, schema):
        self.prompts.append(prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return gateway.ProviderAnswer(json.dumps(self.answer), 1200, 300, self.model)


@pytest.fixture
def model() -> Iterator[FakeModel]:
    fake = FakeModel(
        {
            "records": [
                {
                    "po_number": "4501234567",
                    "buyer_name": "Falabella",
                    "ship_date": "2027-05-15",
                    "currency": "USD",
                    "delivery_term": "FOB",
                    "lines": [
                        {
                            "key": "1",
                            "style": "FX-1001",
                            "color_name": "NAVY",
                            "sizes": {"ONE": 12000},
                            "unit_price": 4.25,
                        }
                    ],
                }
            ]
        }
    )
    gateway.use_provider(fake)
    yield fake
    gateway.use_provider(None)


def run_ai() -> worker.WorkResult:
    with use_context(JOB):
        return worker.work(duration=0)


def draft_of(version) -> Draft:
    return Draft.objects.get(version=version)


def as_reviewer(tenant, user=None):
    return use_context(ctx(tenant, user or tenant["user"]))


# --- the workflow ----------------------------------------------------------------------------------
def test_order_sheet_is_drafted_by_the_fixed_reader(tenant, store, types, masters_data):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()  # scan, read, classify → DocumentVersionProcessed → queued
    run = ExtractionRun.objects.get(version=version)
    assert run.status == RunStatus.QUEUED

    assert run_ai().done == 1
    run.refresh_from_db()
    assert (run.status, run.engine, run.reader, run.record_count) == (RunStatus.DONE, Engine.FIXED_READER,
                                                                       "order_sheet", 1)  # fmt: skip
    draft = draft_of(version)
    assert draft.status == DraftStatus.READY_FOR_REVIEW
    assert draft.reference == "PO-77"
    assert draft.payload["total_quantity"] == 350
    assert draft.matches["buyer_name"]["score"] == 100
    assert draft.band == Band.GREEN
    assert not draft.blocking
    fields = {f.path: f for f in ExtractionField.objects.filter(draft=draft)}
    assert fields["lines.L001.sizes.M"].value == 200
    assert fields["lines.L001.sizes.M"].support == 100
    assert fields["po_number"].locator["sheet"]
    assert Invocation.objects.count() == 0  # no model call for a known layout
    assert AuditLog.objects.filter(action="AI_DRAFT_CREATED", entity_id=str(draft.pk)).exists()


def test_a_cencosud_workbook_goes_from_upload_to_draft(tenant, store, types, masters_data, tmp_path):
    """Nobody says what it is: intake types it, the layout names the reader, and the reader opens the
    stored workbook itself (text prices, typed numbers)."""
    cencosud_pi(tmp_path / "pi.xlsx")
    version = only_version(upload(tenant, ("pi.xlsx", (tmp_path / "pi.xlsx").read_bytes())))
    process()
    assert run_ai().done == 1
    run = ExtractionRun.objects.get(version=version)
    assert (run.status, run.reader, run.doc_type) == (RunStatus.DONE, "cencosud_pi", "BUYER_PO")
    draft = draft_of(version)
    assert (draft.reference, draft.payload["total_quantity"]) == ("PI27X", 30)
    assert draft.payload["lines"][0]["unit_price"] == 7.2
    assert "PI_AS_PO" in {c["code"] for c in draft.reader_checks}
    assert Invocation.objects.count() == 0


def test_review_approval_and_erp_save(tenant, store, types, masters_data, target, order_policy, people):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    draft = draft_of(version)

    with as_reviewer(tenant):
        corrected = review.correct(
            draft.pk,
            draft.row_version,
            [review.Change("replace", "lines.L001.sizes.M", 250), review.Change("replace", "season", "SS27")],
        )
    assert corrected.payload["total_quantity"] == 400  # derived totals are recomputed
    assert corrected.correction_count == 3  # the two changes and the line amount that follows them
    assert corrected.payload["lines"][0]["amount"] == 1575  # (100 + 250) × 4.50
    field = ExtractionField.objects.get(draft=draft, path="lines.L001.sizes.M")
    assert (field.extracted_value, field.value, field.corrected) == (200, 250, True)
    assert target.saved == []

    with as_reviewer(tenant):
        submitted = review.submit(draft.pk, corrected.row_version)
    assert submitted.status == DraftStatus.PENDING_APPROVAL
    assert target.saved == []  # nothing reaches the ERP before a person approves

    request = ApprovalRequest.objects.get(pk=submitted.approval_request_id)
    assert request.attributes["ai_band"] == "GREEN"
    decide(tenant, people["bh"], request, Decision.APPROVE)

    saved = Draft.objects.get(pk=draft.pk)
    assert saved.status == DraftStatus.SAVED
    assert saved.saved_ref == "SO-0001"
    assert target.saved[0]["lines"][0]["sizes"]["M"] == 250
    actions = set(AuditLog.objects.filter(entity_id=str(draft.pk)).values_list("action", flat=True))
    assert {"AI_DRAFT_CREATED", "AI_DRAFT_CORRECTED", "AI_DRAFT_SUBMITTED", "AI_DRAFT_SAVED"} <= actions


def test_returned_approval_goes_back_to_the_reviewer(tenant, store, types, masters_data, target, order_policy,
                                                     people):  # fmt: skip
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    draft = draft_of(version)
    with as_reviewer(tenant):
        submitted = review.submit(draft.pk, draft.row_version)
    request = ApprovalRequest.objects.get(pk=submitted.approval_request_id)
    decide(tenant, people["bh"], request, Decision.RETURN, comment="Check the price")
    back = Draft.objects.get(pk=draft.pk)
    assert back.status == DraftStatus.READY_FOR_REVIEW
    assert back.approval_request_id is None
    assert target.saved == []


def test_a_rule_error_blocks_submission(tenant, store, types, masters_data, target, order_policy):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    draft = draft_of(version)
    with as_reviewer(tenant):
        broken = review.correct(
            draft.pk, draft.row_version, [review.Change("replace", "ship_date", "2025-12-01")]
        )
        assert broken.blocking
        assert broken.band == Band.RED
        with pytest.raises(review.RuleBlocked):
            review.submit(draft.pk, broken.row_version)


def test_unknown_buyer_is_blocked_until_master_data_exists(tenant, store, types, target, order_policy):
    Currency.objects.filter(code="USD").update(is_active=True)
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    draft = draft_of(version)
    assert draft.blocking
    results = {r["code"]: r for r in draft.rule_results}
    assert results["ORD-BUYER-MATCH"]["outcome"] == "ERROR"


def test_without_a_save_target_drafts_can_be_reviewed_but_not_submitted(tenant, store, types, masters_data):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    draft = draft_of(version)
    with as_reviewer(tenant):
        with pytest.raises(review.NoSaveTarget):
            review.submit(draft.pk, draft.row_version)
        rejected = review.reject(draft.pk, draft.row_version, "Duplicate of an order keyed by hand")
    assert rejected.status == DraftStatus.REJECTED


def test_unknown_layout_is_read_by_the_model_and_verified(tenant, store, types, masters_data, model):
    version = only_version(upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES))))
    process()
    assert run_ai().done == 1
    run = ExtractionRun.objects.get(version=version)
    assert (run.status, run.engine, run.model) == (RunStatus.DONE, Engine.AI_MODEL, "fake-model-1")
    draft = draft_of(version)
    fields = {f.path: f for f in ExtractionField.objects.filter(draft=draft)}
    assert fields["po_number"].support == 95  # the model's value is printed in the document
    assert fields["lines.L001.unit_price"].support == 95
    assert draft.band != Band.GREEN  # a model read is never auto-trusted: AI_READ warning caps it
    assert "AI_READ" in {c["code"] for c in draft.reader_checks}
    call = Invocation.objects.get()
    assert (call.outcome, call.input_tokens, call.output_tokens) == ("OK", 1200, 300)
    assert call.cost_usd > 0
    assert "<<<DOCUMENT" in model.prompts[0]


def test_without_a_model_an_unknown_layout_waits_for_a_person(tenant, store, types):
    version = only_version(upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES))))
    process()
    run_ai()
    run = ExtractionRun.objects.get(version=version)
    assert run.status == RunStatus.NO_READER
    assert not Draft.objects.exists()


def test_model_outage_is_retried(tenant, store, types, masters_data, model):
    model.answer = gateway.AiTemporaryError("503 from provider")
    version = only_version(upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES))))
    process()
    assert run_ai().retried == 1
    run = ExtractionRun.objects.get(version=version)
    assert (run.status, run.attempts) == (RunStatus.QUEUED, 1)
    assert Invocation.objects.get().outcome == "ERROR"


def test_kill_switch_and_budget(tenant, store, types, masters_data, model):
    CompanySetting.objects.create(company=tenant["fx"], ai_enabled=False)
    version = only_version(upload(tenant, ("PO 4501234567.pdf", make_pdf(*PO_LINES))))
    process()
    assert not ExtractionRun.objects.filter(version=version).exists()  # AI off: nothing queued

    CompanySetting.objects.filter(company=tenant["fx"]).update(
        ai_enabled=True, monthly_budget_usd=Decimal("0")
    )
    with pytest.raises(gateway.AiBudgetExhausted):
        gateway.generate(task="t", prompt_key="docintel.classify", values={"document": "x"},
                         company_id=tenant["fx"].pk, group_id=tenant["group"].pk)  # fmt: skip
    assert model.prompts == []


def test_a_new_run_supersedes_open_drafts(tenant, store, types, masters_data):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    first = draft_of(version)
    with as_reviewer(tenant):
        worker.request_run(version.pk)
    run_ai()
    first.refresh_from_db()
    assert first.status == DraftStatus.SUPERSEDED
    assert Draft.objects.filter(version=version, status=DraftStatus.READY_FOR_REVIEW).count() == 1


def test_choosing_the_type_queues_extraction(tenant, store, types, masters_data):
    batch = upload(tenant, ("orders.csv", ORDER_CSV))  # no type: the classifier is unsure
    version = only_version(batch)
    process()
    document = Document.objects.get(pk=version.document_id)
    if document.doc_type_id is None:
        assert not ExtractionRun.objects.filter(version=version).exists()  # no model to classify it
        with as_reviewer(tenant):
            update_document(
                document.pk, DocumentChange(row_version=document.row_version, doc_type="SALES_ORDER_EXCEL")
            )
    assert ExtractionRun.objects.filter(version=version, status=RunStatus.QUEUED).exists()


def test_drafts_are_company_scoped(tenant, store, types, masters_data, as_app_role):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    other = RequestContext(correlation_id="t", user_id=tenant["user"].pk, group_id=tenant["group"].pk,
                           company_ids=(tenant["ig"].pk,), active_company_id=tenant["ig"].pk)  # fmt: skip
    with as_app_role(other):
        assert Draft.objects.count() == 0
        assert ExtractionField.objects.count() == 0
    with as_app_role(ctx(tenant, tenant["user"])):
        assert Draft.objects.filter(version=version).count() == 1
        with connection.cursor() as c:
            c.execute("UPDATE ai.invocation SET cost_usd = 0")
            assert c.rowcount == 0  # no UPDATE policy: the call log cannot be rewritten
        with pytest.raises(DatabaseError, match="row-level"), transaction.atomic(), connection.cursor() as c:
            c.execute(INSERT_INVOCATION, [str(tenant["ig"].pk)])


# --- API -------------------------------------------------------------------------------------------
@pytest.fixture
def allow_ai(tenant) -> None:
    allow(tenant["user"], "ai.manage_automation", "rules.manage_settings")


def test_api_review_flow(tenant, store, types, masters_data, target, order_policy, api, allow_ai):
    only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    client = api(tenant["user"])

    assert client.get("/api/v1/ai/status").json()["provider"] == "none"
    runs = client.get("/api/v1/ai/runs").json()
    assert runs["results"][0]["draft_count"] == 1
    listing = client.get("/api/v1/ai/drafts?band=GREEN&q=PO-77").json()
    assert listing["count"] == 1
    draft_id = listing["results"][0]["id"]

    detail = client.get(f"/api/v1/ai/drafts/{draft_id}").json()
    assert detail["target"] == {"subject_type": "test.sale_order", "label": "Test sale order"}
    assert any(f["path"] == "lines.L002.sizes.L" for f in detail["fields"])

    patched = client.patch(
        f"/api/v1/ai/drafts/{draft_id}",
        {"row_version": detail["row_version"], "changes": [{"op": "remove_line", "path": "lines.L002"}]},
        format="json",
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["total_quantity"] == 300

    stale = client.post(f"/api/v1/ai/drafts/{draft_id}/submit", {"row_version": 1}, format="json")
    assert stale.status_code == 409
    sent = client.post(
        f"/api/v1/ai/drafts/{draft_id}/submit", {"row_version": patched.json()["row_version"]}, format="json"
    )
    assert sent.status_code == 200, sent.content
    assert sent.json()["status"] == "PENDING_APPROVAL"

    policies = client.get("/api/v1/ai/policies").json()
    assert {p["doc_type"] for p in policies} >= {"BUYER_PO", "SALES_ORDER_EXCEL"}
    off = client.put("/api/v1/ai/policies/BUYER_PO", {"level": "L0", "green_threshold": 95,
                                                      "amber_threshold": 70}, format="json")  # fmt: skip
    assert off.json()["level"] == "L0"
    rules_ = client.get("/api/v1/rules/").json()
    assert "ORD-LINE-AMOUNT" in {r["code"] for r in rules_}
    changed = client.put("/api/v1/rules/ORD-SHIP-PAST", {"enabled": False}, format="json")
    assert changed.json()["enabled"] is False
    locked = client.put("/api/v1/rules/ORD-READER-CHECKS", {"enabled": False}, format="json")
    assert locked.status_code == 400
    assert "cannot be switched off" in str(locked.json())


def test_api_needs_permissions(tenant, store, types, masters_data, people, api):
    version = only_version(upload(tenant, ("orders.csv", ORDER_CSV), doc_type="SALES_ORDER_EXCEL"))
    process()
    run_ai()
    client = api(people["mgmt"])
    draft = draft_of(version)
    assert client.get(f"/api/v1/ai/drafts/{draft.pk}").status_code == 404  # nothing is open
    allow(people["mgmt"], "ai.view_drafts", "documents.view")
    assert client.get(f"/api/v1/ai/drafts/{draft.pk}").json()["can_review"] is False
    assert client.post(f"/api/v1/ai/drafts/{draft.pk}/reject", {"row_version": 1, "reason": "not ours"},
                       format="json").status_code == 403  # fmt: skip
    assert client.post(f"/api/v1/ai/versions/{version.pk}/extract").status_code == 403
    assert client.put("/api/v1/ai/settings", {"ai_enabled": False}, format="json").status_code == 403


def test_problem_codes_are_stable():
    assert issubclass(review.RuleBlocked, BusinessRuleViolation)
    assert review.RuleBlocked.code == "rule_blocked"
    assert review.NoSaveTarget.code == "no_save_target"
    assert review.DraftNotReviewable.code == "draft_not_reviewable"
    assert gateway.AiUnavailable.code == "ai_unavailable"
