"""The whole workflow on the ERP Agent's real sample documents: upload → classify → extract → rules →
duplicates → review → approval → save. The last step saves into a stand-in, because no ERP module
owns the Sale Order yet; everything before it is the production code.

The files are buyer documents and stay out of this repository: set ``DOCINTEL_SAMPLES`` to the ERP
Agent's ``tests/samples`` folder (read only; ``expected.json`` sits beside it) to run this test.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fortunex.modules.masters import services as masters
from fortunex.modules.masters.domain.rules import PartyStatus
from fortunex.modules.masters.models import Currency, Party
from fortunex.platform.ai import review, worker
from fortunex.platform.ai.domain.rules import DraftStatus, Engine
from fortunex.platform.ai.models import Draft, Invocation
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.documents.domain.rules import Outcome
from fortunex.platform.documents.models import Document
from tests.integration.approvals_support import decide
from tests.integration.test_ai_platform import as_reviewer, order_policy, run_ai, target
from tests.integration.test_documents import process, store, types, upload

__all__ = ["order_policy", "store", "target", "types"]

SAMPLES = Path(os.environ.get("DOCINTEL_SAMPLES", ""))
EXPECTED = SAMPLES / "../expected.json"

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(
        not os.environ.get("DOCINTEL_SAMPLES") or not EXPECTED.is_file(),
        reason="DOCINTEL_SAMPLES is not set to the ERP Agent's tests/samples folder",
    ),
]


def expected_orders() -> dict[str, tuple[float, float]]:
    """PO number → (pieces, amount) of every buyer order the ERP Agent reads as READY."""
    cases = json.loads(EXPECTED.read_text(encoding="utf-8"))
    return {
        i["ref"]: (i["pcs"], round(i["amount"], 2))
        for case in cases.values()
        for i in case.get("items", [])
        if i.get("route") == "wf_po_order" and i.get("status") == "READY"
    }


def open_drafts() -> list[Draft]:
    return list(Draft.objects.filter(status=DraftStatus.READY_FOR_REVIEW).order_by("created_at"))


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_real_documents_from_upload_to_save(tenant, store, types, target, order_policy, people):
    Currency.objects.filter(code="USD").update(is_active=True)
    files = [(f.name, f.read_bytes()) for f in sorted(SAMPLES.iterdir()) if f.is_file()]
    outcomes = [upload(tenant, file).items.get().outcome for file in files]
    assert Outcome.DUPLICATE in outcomes  # the samples hold the same file under two names
    process()
    run_ai()

    # every order the ERP Agent reads, with its pieces and amount, and no draft from any other file
    drafts = open_drafts()
    found = {d.reference: (d.payload["total_quantity"], d.payload["total_amount"]) for d in drafts}
    assert found == expected_orders()
    assert len(drafts) == len(found)
    assert {d.engine for d in drafts} == {Engine.FIXED_READER}
    assert not Invocation.objects.exists()
    for d in drafts:
        for printed, total in (
            ("printed_total_quantity", "total_quantity"),
            ("printed_total_amount", "total_amount"),
        ):
            if d.payload.get(printed) is not None:
                assert d.payload[printed] == pytest.approx(d.payload[total], abs=0.05), (d.reference, printed)
        for line in d.payload["lines"]:
            assert line["unit_price"], (d.reference, line["key"])
            assert sum(line["sizes"].values()) == line["quantity"]
            if line.get("pack_size"):  # cartons × pieces per carton, price per carton ÷ pieces
                assert line["cartons"] * line["pack_size"] == line["quantity"], (d.reference, line["key"])
                assert line["carton_price"] / line["pack_size"] == pytest.approx(line["unit_price"], abs=5e-5)

    # nothing can be sent before its buyer is in master data
    assert all(d.blocking for d in drafts)
    for n, name in enumerate(sorted({d.payload["buyer_name"] for d in drafts}), start=1):
        with as_reviewer(tenant):
            party = masters.create_party(
                masters.PartyInput(code=f"BUY{n}", name=name, roles=["CUSTOMER"], country_code="US")
            )
        Party.objects.filter(pk=party.pk).update(status=PartyStatus.ACTIVE)

    # review and approve each order; nothing is saved before its approval
    for n, d in enumerate(drafts):
        with as_reviewer(tenant):
            checked = review.recheck(d.pk, d.row_version)
            assert not checked.blocking, (d.reference, checked.rule_results)
            sent = review.submit(checked.pk, checked.row_version)
        assert len(target.saved) == n
        request = ApprovalRequest.objects.get(pk=sent.approval_request_id)
        decide(tenant, people["bh"], request, Decision.APPROVE)
        assert len(target.saved) == n + 1
        steps = AuditLog.objects.filter(entity_id=str(d.pk)).values_list("action", flat=True)
        assert {"AI_DRAFT_CREATED", "AI_DRAFT_SUBMITTED", "AI_DRAFT_SAVED"} <= set(steps)

    # the same files again make no document; reading a saved one again makes no second order
    count = Document.objects.count()
    for file, outcome in zip(files, outcomes, strict=True):
        again = upload(tenant, file).items.get().outcome
        assert again == (Outcome.DUPLICATE if outcome == Outcome.ACCEPTED else outcome), file[0]
    assert Document.objects.count() == count
    for version_id in {d.version_id for d in drafts}:
        with as_reviewer(tenant):
            worker.request_run(version_id)
    run_ai()
    second = open_drafts()
    assert {d.reference for d in second} == set(found)
    assert all("ORD-ALREADY-ORDERED" in {r["code"] for r in d.rule_results} for d in second)
    for d in second:
        with as_reviewer(tenant), pytest.raises(review.RuleBlocked):
            review.submit(d.pk, d.row_version)
    assert len(target.saved) == len(found)
