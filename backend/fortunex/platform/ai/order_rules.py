"""Business rules of a buyer order draft (subject ``BUYER_ORDER``).

They check what a person must not have to re-add by hand: the order's arithmetic, its dates, its
master data, re-sent POs, and the fixed reader's own findings. The Sale Order module adds its own
rules for the record it saves (the same engine, run for manual entry too).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date
from typing import Any

from fortunex.docintel.schemas import REQUIRED_FIELDS, label, matches
from fortunex.platform.ai.domain.confidence import covers
from fortunex.platform.ai.domain.rules import COMMITTED_DRAFT_STATUSES, DraftStatus
from fortunex.platform.rules.engine import BoundRule, Finding, Severity, rule

SUBJECT = "BUYER_ORDER"
NOT_IN_DOCUMENT = "ORD-NOT-IN-DOCUMENT"


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _lines(payload: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    for line in payload.get("lines") or []:
        if isinstance(line, dict):
            yield line


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


@rule(
    SUBJECT,
    code="ORD-LINE-AMOUNT",
    severity=Severity.ERROR,
    description="Line amount = pieces × unit price (carton lines: price rounding allowed)",
    params={"tolerance": 0.05},
)
def line_amount(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    tolerance = float(r.param("tolerance"))
    for line in _lines(payload):
        qty, price, amount = (
            _num(line.get("quantity")),
            _num(line.get("unit_price")),
            _num(line.get("amount")),
        )
        if qty is None or price is None or amount is None:
            continue
        allowed = tolerance + (qty * 0.00005 if line.get("pack_size") else 0)
        if abs(qty * price - amount) > allowed:
            yield Finding(
                f"Line {line.get('key')} {line.get('style', '')}: {qty:g} × {price:g} = {qty * price:,.2f}, "
                f"not {amount:,.2f}.",
                (f"lines.{line.get('key')}.amount", f"lines.{line.get('key')}.unit_price"),
            )


@rule(
    SUBJECT,
    code="ORD-TOTAL-AMOUNT",
    severity=Severity.ERROR,
    description="The lines add up to the PO's printed total amount",
    params={"tolerance": 0.05},
)
def total_amount(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    printed, total = _num(payload.get("printed_total_amount")), _num(payload.get("total_amount"))
    if printed is not None and total is not None and abs(printed - total) > float(r.param("tolerance")):
        yield Finding(
            f"The lines add up to {total:,.2f} but the PO's total is {printed:,.2f}.", ("total_amount",)
        )


@rule(
    SUBJECT,
    code="ORD-TOTAL-QTY",
    severity=Severity.ERROR,
    description="The lines add up to the PO's printed total quantity",
    params={"tolerance": 0.5},
)
def total_quantity(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    printed, total = _num(payload.get("printed_total_quantity")), _num(payload.get("total_quantity"))
    if printed is not None and total is not None and abs(printed - total) > float(r.param("tolerance")):
        yield Finding(
            f"The lines add up to {total:g} pieces but the PO's total is {printed:g}.", ("total_quantity",)
        )


@rule(SUBJECT, code="ORD-PRICE", severity=Severity.ERROR, description="Every line has a price above 0")
def prices(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    for line in _lines(payload):
        price = _num(line.get("unit_price"))
        if not price or price <= 0:
            yield Finding(
                f"Line {line.get('key')} {line.get('style', '')}: no price. Prices are never guessed.",
                (f"lines.{line.get('key')}.unit_price",),
            )


@rule(SUBJECT, code="ORD-QTY", severity=Severity.ERROR, description="Every line orders at least one piece")
def quantities(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    for line in _lines(payload):
        if not _num(line.get("quantity")):
            yield Finding(
                f"Line {line.get('key')} {line.get('style', '')}: no pieces ordered.",
                (f"lines.{line.get('key')}.sizes",),
            )


@rule(
    SUBJECT,
    code="ORD-DATE-ORDER",
    severity=Severity.ERROR,
    description="Ship date is on or after the PO date",
)
def date_order(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    po, ship, due = (
        _date(payload.get("po_date")),
        _date(payload.get("ship_date")),
        _date(payload.get("delivery_date")),
    )
    if po and ship and ship < po:
        yield Finding(f"Ship date {ship:%d-%b-%Y} is before the PO date {po:%d-%b-%Y}.", ("ship_date",))
    if ship and due and due < ship:
        yield Finding(
            f"Delivery date {due:%d-%b-%Y} is before the ship date {ship:%d-%b-%Y}.", ("delivery_date",)
        )


@rule(
    SUBJECT,
    code="ORD-SHIP-PAST",
    severity=Severity.WARNING,
    description="The ship date has not passed",
)
def ship_not_past(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    ship, today = _date(payload.get("ship_date")), _date(r.fact("today"))
    if ship and today and ship < today:
        yield Finding(f"The ship date {ship:%d-%b-%Y} has already passed: check the PO.", ("ship_date",))


@rule(
    SUBJECT,
    code="ORD-BUYER-MATCH",
    severity=Severity.ERROR,
    description="The buyer is a party in master data",
    params={"min_score": 90},
)
def buyer_match(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    yield from _matched(payload, r, "buyer_name", "party.buyer", "buyer")


@rule(
    SUBJECT,
    code="ORD-CURRENCY-MATCH",
    severity=Severity.ERROR,
    description="The currency is an active currency",
    params={"min_score": 100},
)
def currency_match(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    yield from _matched(payload, r, "currency", "currency", "currency")


def _matched(payload: Mapping[str, Any], r: BoundRule, path: str, kind: str, what: str) -> Iterator[Finding]:
    if kind not in r.fact("matcher_kinds", ()):  # the module that owns this master data is not installed
        return
    value = payload.get(path)
    if not value:
        yield Finding(f"{label(path)} is missing.", (path,))
        return
    found = (r.fact("matches", {}) or {}).get(path) or {}
    if int(found.get("score", 0)) < int(r.param("min_score")):
        hint = f" Closest: {found['candidates'][0]['label']}." if found.get("candidates") else ""
        yield Finding(
            f"The {what} '{value}' is not in master data: choose an existing one or have it created.{hint}",
            (path,),
        )


@rule(
    SUBJECT,
    code="ORD-ALREADY-ORDERED",
    severity=Severity.ERROR,
    description="The PO is not already saved in the ERP or waiting for approval",
    locked=True,
)
def already_ordered(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    """One PO is booked once. A revised PO changes the saved order; it does not make a second one."""
    for other in r.fact("duplicates", ()) or ():
        if other["status"] not in COMMITTED_DRAFT_STATUSES:
            continue
        where = (
            f"saved as {other.get('ref') or other['title']}: for a revised PO, change that record"
            if other["status"] == DraftStatus.SAVED
            else f"waiting for approval as {other['title']}"
        )
        yield Finding(
            f"PO {payload.get('po_number')} of this buyer is already {where}. Reject this draft.",
            ("po_number",),
        )


@rule(
    SUBJECT,
    code="ORD-SAME-ORDER",
    severity=Severity.WARNING,
    description="The order is not already here under another document number (proforma and PO)",
)
def same_order(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    for other in r.fact("same_order", ()) or ():
        yield Finding(
            f"{other['title']} has the same pieces and amount under number {other['po']}: a proforma and "
            "its PO are one order. Send only one of them for approval.",
            ("po_number",),
        )


#: A value the engine could not find in the document matters most in these fields. The buyer is
#: left out: it is checked against master data, and buyers print their name in many ways.
MUST_BE_IN_DOCUMENT = tuple(p for p in REQUIRED_FIELDS[SUBJECT] if p != "buyer_name")


@rule(
    SUBJECT,
    code=NOT_IN_DOCUMENT,
    severity=Severity.ERROR,
    description="Every value the AI read is printed in the document, or a person confirmed it",
    locked=True,
)
def printed_in_document(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    """The AI never supplies a price, a quantity or a date: a value that is not in the document goes
    no further until a person corrects it, or confirms it against the document."""
    for item in r.fact("unsupported", ()) or ():
        path = item["path"]
        if any(matches(p, path) for p in MUST_BE_IN_DOCUMENT):
            yield Finding(
                f"{label(path)}: {item['value']} was not found in the document. Correct it, or confirm it.",
                (path,),
            )


@rule(
    SUBJECT,
    code="ORD-DUPLICATE-PO",
    severity=Severity.WARNING,
    description="The PO was not received before from the same buyer",
)
def duplicate(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    for other in r.fact("duplicates", ()) or ():
        if other["status"] in COMMITTED_DRAFT_STATUSES:
            continue  # ORD-ALREADY-ORDERED
        yield Finding(
            f"PO {payload.get('po_number')} of this buyer is already in draft {other['title']} "
            f"({other['status'].replace('_', ' ').lower()}): a revised PO or a re-send?",
            ("po_number",),
        )


@rule(
    SUBJECT,
    code="ORD-READER-CHECKS",
    severity=Severity.ERROR,
    description="The fixed reader's own checks of the document (Hub READY / CHECK / ERROR)",
    locked=True,
)
def reader_checks(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    """An error the reader found blocks the draft until a person corrects a field it concerns; a
    finding about the whole document (no field) can only be cleared by rejecting the draft and
    entering the order by hand. Warnings are reported by ``ORD-READER-NOTES``."""
    corrected = r.fact("corrected_paths", ()) or ()
    for check in r.fact("reader_checks", ()) or ():
        if check.get("severity") != "ERROR":
            continue
        path = check.get("path", "")
        if path and any(covers(path, c) or covers(c, path) or c == path for c in corrected):
            continue
        yield Finding(check.get("message", ""), (path,) if path else ())


@rule(
    SUBJECT,
    code="ORD-READER-NOTES",
    severity=Severity.WARNING,
    description="The reader's notes a person must look at",
    locked=True,
)
def reader_notes(payload: Mapping[str, Any], r: BoundRule) -> Iterator[Finding]:
    for check in r.fact("reader_checks", ()) or ():
        if check.get("severity") == "WARNING":
            path = check.get("path", "")
            yield Finding(check.get("message", ""), (path,) if path else ())
