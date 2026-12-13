"""The business rules engine, the order rules and confidence scoring (no database)."""

from __future__ import annotations

from datetime import date

import pytest

from fortunex.platform.ai import order_rules  # noqa: F401 - registers the BUYER_ORDER rules
from fortunex.platform.ai.domain.confidence import FieldScore, band, draft_confidence, rule_cap
from fortunex.platform.ai.domain.dedupe import base_number, order_key, po_key
from fortunex.platform.ai.domain.rules import Band, DraftStatus, check_draft_transition
from fortunex.platform.rules import engine
from fortunex.platform.rules.engine import Finding, Outcome, RuleContext, RuleSettingValue, Severity
from fortunex.shared_kernel.domain.errors import InvalidStateTransition

SUBJECT = "TEST_SUBJECT"


@engine.rule(SUBJECT, code="TST-POSITIVE", severity=Severity.ERROR, description="Must be positive",
             params={"minimum": 0})  # fmt: skip
def _positive(payload, r):
    if payload["value"] <= r.param("minimum"):
        yield Finding(f"Value must exceed {r.param('minimum')}.", ("value",))


@engine.rule(SUBJECT, code="TST-CRASH", severity=Severity.WARNING, description="Crashes")
def _crash(payload, r):
    raise RuntimeError("boom")


def ctx(**settings: RuleSettingValue) -> RuleContext:
    return RuleContext(company_id=None, group_id=None, settings=settings)


def by_code(results):
    return {r.code: r for r in results}


# --- engine ----------------------------------------------------------------------------------------
def test_rule_passes_fails_and_a_crash_is_an_error_not_an_exception():
    results = by_code(engine.evaluate(SUBJECT, {"value": 0}, ctx()))
    assert results["TST-POSITIVE"].outcome == Outcome.ERROR
    assert results["TST-POSITIVE"].paths == ("value",)
    assert results["TST-CRASH"].outcome == Outcome.ERROR  # a broken rule never lets a record through
    assert engine.blocking(results.values())


def test_company_settings_change_parameters_and_disable_rules():
    settings = {
        "TST-POSITIVE": RuleSettingValue(params={"minimum": -5}),
        "TST-CRASH": RuleSettingValue(enabled=False),
    }
    results = by_code(engine.evaluate(SUBJECT, {"value": 0}, ctx(**settings)))
    assert results["TST-POSITIVE"].outcome == Outcome.PASS
    assert "TST-CRASH" not in results


def test_rule_codes_and_parameters_are_checked():
    with pytest.raises(ValueError, match="must look like"):
        engine.register(engine.Rule(SUBJECT, "bad code", Severity.ERROR, "x", lambda p, r: None))
    positive = engine.find("TST-POSITIVE")
    assert positive is not None
    assert engine.clean_params(positive, {"minimum": 3}) == {"minimum": 3}
    with pytest.raises(ValueError, match="minimum"):
        engine.clean_params(positive, {"minimum": "three"})
    with pytest.raises(ValueError, match="unknown"):
        engine.clean_params(positive, {"unknown": 1})


# --- order rules -----------------------------------------------------------------------------------
def order(**overrides):
    payload = {
        "po_number": "PO-1",
        "buyer_name": "Falabella",
        "currency": "USD",
        "po_date": "2026-01-10",
        "ship_date": "2026-03-01",
        "lines": [
            {
                "key": "L001",
                "style": "FX-1",
                "color_name": "NAVY",
                "sizes": {"M": 10, "L": 10},
                "unit_price": 2.5,
                "quantity": 20,
                "amount": 50,
            }
        ],
        "total_quantity": 20,
        "total_amount": 50,
    }
    payload.update(overrides)
    return payload


def order_ctx(**facts):
    return RuleContext(company_id=None, group_id=None, facts={"today": date(2026, 1, 15), **facts})


def test_a_consistent_order_passes_every_rule():
    results = engine.evaluate("BUYER_ORDER", order(), order_ctx())
    failing = [r for r in results if r.outcome != Outcome.PASS]
    assert failing == []


def test_wrong_line_amount_and_dates_block_the_order():
    bad = order(ship_date="2026-01-01")
    bad["lines"][0]["amount"] = 70
    results = by_code(engine.evaluate("BUYER_ORDER", bad, order_ctx()))
    assert results["ORD-LINE-AMOUNT"].outcome == Outcome.ERROR
    assert results["ORD-DATE-ORDER"].outcome == Outcome.ERROR
    assert engine.blocking(results.values())


def test_master_matches_only_count_when_a_matcher_is_installed():
    payload = order()
    weak = {"buyer_name": {"score": 40}, "currency": {"score": 100}}
    without = by_code(engine.evaluate("BUYER_ORDER", payload, order_ctx(matches=weak, matcher_kinds=set())))
    assert without["ORD-BUYER-MATCH"].outcome == Outcome.PASS
    kinds = {"party.buyer", "currency"}
    with_ = by_code(engine.evaluate("BUYER_ORDER", payload, order_ctx(matches=weak, matcher_kinds=kinds)))
    assert with_["ORD-BUYER-MATCH"].outcome == Outcome.ERROR


def test_reader_errors_are_locked_rules():
    locked = engine.find("ORD-READER-CHECKS")
    assert locked is not None
    assert locked.locked
    off = {"ORD-READER-CHECKS": RuleSettingValue(enabled=False)}
    check = {"severity": "ERROR", "code": "QTY_TOTAL", "message": "Totals differ", "path": "total_quantity"}
    facts = {"reader_checks": [check]}
    ctx_ = RuleContext(
        company_id=None, group_id=None, settings=off, facts={"today": date(2026, 1, 15), **facts}
    )
    results = by_code(engine.evaluate("BUYER_ORDER", order(), ctx_))
    assert results["ORD-READER-CHECKS"].outcome == Outcome.ERROR  # a company cannot switch it off


# --- confidence ------------------------------------------------------------------------------------
def test_field_confidence_is_the_weakest_signal():
    assert FieldScore("po_number", 95, None, 100, True).confidence == 95
    assert FieldScore("buyer_name", 100, 70, 100, True).confidence == 70
    assert FieldScore("lines.L001.unit_price", 100, None, rule_cap("lines.L001", ["lines.L001"], []),
                      True).confidence == 0  # fmt: skip
    assert rule_cap("lines.L001.style", [], ["lines.L001"]) == 59


def test_draft_confidence_and_bands():
    fields = [FieldScore("a", 100, None, 100, True), FieldScore("b", 40, None, 100, False)]
    assert draft_confidence(97.0, fields) == 97  # optional fields do not pull it down
    assert draft_confidence(80.0, fields) == 80  # classification caps it
    assert draft_confidence(99, []) == 0
    assert band(95, 90, 60) == Band.GREEN
    assert band(60, 90, 60) == Band.AMBER
    assert band(59, 90, 60) == Band.RED


def test_draft_state_machine():
    check_draft_transition(DraftStatus.READY_FOR_REVIEW, DraftStatus.PENDING_APPROVAL)
    check_draft_transition(DraftStatus.PENDING_APPROVAL, DraftStatus.SAVED)
    with pytest.raises(InvalidStateTransition):
        check_draft_transition(DraftStatus.READY_FOR_REVIEW, DraftStatus.SAVED)  # never without approval
    with pytest.raises(InvalidStateTransition):
        check_draft_transition(DraftStatus.SAVED, DraftStatus.READY_FOR_REVIEW)


# --- one order, one key ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("PO-77", "po 77", True),
        ("09838-00", "0983800", True),
        ("PO#4501234567", "PO 4501234567", True),
        ("4501\u20111", "4501-1", True),  # a non-breaking hyphen pasted from a PDF
        ("4501/1", "4501/2", False),  # two deliveries of one PO
        ("4501/1", "45011", False),
        ("MV27PE1FOT-1", "MV27PE1FOT-2", False),
    ],
)
def test_po_numbers_are_compared_without_their_punctuation(a, b, same):
    assert (po_key(a) == po_key(b)) is same


def test_order_key_prefers_the_matched_buyer():
    matched = {"buyer_name": {"id": "p1", "score": 95}}
    weak = {"buyer_name": {"id": "p1", "score": 60}}
    one = order_key("BUYER_ORDER", {"po_number": "PO-1", "buyer_name": "FALABELLA S.A."}, matched)
    two = order_key("BUYER_ORDER", {"po_number": "PO 1", "buyer_name": "Falabella Retail"}, matched)
    assert one == two == "party:p1|PO1"
    assert order_key("BUYER_ORDER", {"po_number": "PO-1", "buyer_name": "Falabella S.A."}, weak) == (
        "name:FALABELLASA|PO1"
    )
    assert order_key("BUYER_ORDER", {"po_number": " ", "buyer_name": "X"}, {}) == ""
    assert base_number("MV27CL1FOT-4") == base_number("MV27CL1FOT/1") == "MV27CL1FOT"


def test_new_order_rules_cannot_be_switched_off():
    for code in ("ORD-ALREADY-ORDERED", "ORD-NOT-IN-DOCUMENT"):
        found = engine.find(code)
        assert found is not None
        assert found.locked
        assert found.severity is Severity.ERROR


def test_a_buyer_name_that_is_not_printed_is_left_to_master_data():
    facts = {"unsupported": [{"path": "buyer_name", "value": "X"}, {"path": "season", "value": "SS27"}]}
    results = by_code(engine.evaluate("BUYER_ORDER", order(), order_ctx(**facts)))
    assert results["ORD-NOT-IN-DOCUMENT"].outcome == Outcome.PASS
    facts = {"unsupported": [{"path": "lines.L001.sizes.M", "value": 10}]}
    results = by_code(engine.evaluate("BUYER_ORDER", order(), order_ctx(**facts)))
    assert results["ORD-NOT-IN-DOCUMENT"].paths == ("lines.L001.sizes.M",)
