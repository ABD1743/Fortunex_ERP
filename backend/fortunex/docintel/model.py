"""The neutral document model the readers produce (AI-native architecture §2.2).

A reader turns one file into zero or more records (one buyer PO file can hold several POs). Each
record carries the reader's own **checks**: the Hub's READY / CHECK / ERROR row messages, now with a
severity and the field they concern. An ERROR means the document contradicts itself (lines do not
add up to the printed total, a pack does not divide into its carton); a WARNING asks a person to
look (a date was assumed, a colour name could not be confirmed).

Payloads are plain JSON (``to_payload``): numbers as JSON numbers, dates as ISO strings, lines with
a stable ``key`` (``L001`` …) so a reviewer's correction of one line keeps pointing at that line
when another is removed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    ERROR = "ERROR"
    WARNING = "WARNING"


@dataclass(frozen=True, slots=True)
class Check:
    severity: Severity
    code: str
    message: str
    path: str = ""  # field path the check concerns, e.g. "lines.L002.sizes" or "total_amount"

    def as_json(self) -> dict[str, str]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "path": self.path,
        }


def error(code: str, message: str, path: str = "") -> Check:
    return Check(Severity.ERROR, code, message, path)


def warning(code: str, message: str, path: str = "") -> Check:
    return Check(Severity.WARNING, code, message, path)


def line_key(n: int) -> str:
    return f"L{n:03d}"


def _num(value: float | None, places: int) -> float | None:
    if value is None:
        return None
    rounded = round(float(value), places)
    return int(rounded) if rounded.is_integer() else rounded


@dataclass(slots=True)
class OrderLine:
    key: str
    style: str
    color_name: str = ""
    color_code: str = ""
    description: str = ""
    sizes: dict[str, float] = field(default_factory=dict)  # size → pieces, in the buyer's size order
    unit_price: float | None = None  # per piece
    pack_size: int | None = None  # pieces per carton for carton-priced (Pxx) lines
    cartons: float | None = None
    carton_price: float | None = None
    amount: float | None = None  # as printed (or quantity × price when the document has no line amount)

    @property
    def quantity(self) -> float:
        return sum(self.sizes.values())

    def to_payload(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "style": self.style,
            "color_name": self.color_name,
            "color_code": self.color_code,
            "description": self.description,
            "sizes": {size: _num(qty, 3) for size, qty in self.sizes.items()},
            "quantity": _num(self.quantity, 3),
            "unit_price": _num(self.unit_price, 4),
            "pack_size": self.pack_size,
            "cartons": _num(self.cartons, 3),
            "carton_price": _num(self.carton_price, 4),
            "amount": _num(self.amount, 2),
        }


@dataclass(slots=True)
class BuyerOrder:
    """A buyer's purchase order (or proforma invoice / order sheet that is an order)."""

    po_number: str
    buyer_name: str = ""
    bill_to: str = ""
    po_date: date | None = None
    ship_date: date | None = None  # ex-factory / ship / ETD
    delivery_date: date | None = None  # due / in-DC
    eta: date | None = None
    currency: str | None = None
    delivery_term: str | None = None  # incoterm
    payment_terms: str = ""
    ship_mode: str = ""
    season: str = ""
    brand: str = ""
    destination: str = ""
    country: str | None = None  # ISO 3166 alpha-2
    lines: list[OrderLine] = field(default_factory=list)
    printed_total_quantity: float | None = None
    printed_total_amount: float | None = None
    checks: list[Check] = field(default_factory=list)

    @property
    def total_quantity(self) -> float:
        return sum(line.quantity for line in self.lines)

    @property
    def total_amount(self) -> float:
        return round(sum(line.amount or 0.0 for line in self.lines), 2)

    @property
    def has_errors(self) -> bool:
        return any(c.severity is Severity.ERROR for c in self.checks)

    def to_payload(self) -> dict[str, Any]:
        iso = lambda d: d.isoformat() if d else None  # noqa: E731
        return {
            "po_number": self.po_number,
            "buyer_name": self.buyer_name,
            "bill_to": self.bill_to,
            "po_date": iso(self.po_date),
            "ship_date": iso(self.ship_date),
            "delivery_date": iso(self.delivery_date),
            "eta": iso(self.eta),
            "currency": self.currency,
            "delivery_term": self.delivery_term,
            "payment_terms": self.payment_terms,
            "ship_mode": self.ship_mode,
            "season": self.season,
            "brand": self.brand,
            "destination": self.destination,
            "country": self.country,
            "lines": [line.to_payload() for line in self.lines],
            "total_quantity": _num(self.total_quantity, 3),
            "total_amount": _num(self.total_amount, 2),
            "printed_total_quantity": _num(self.printed_total_quantity, 3),
            "printed_total_amount": _num(self.printed_total_amount, 2),
        }


@dataclass(slots=True)
class ReaderOutput:
    """What one reader made of one file."""

    reader: str
    doc_type: str
    buyer_format: str
    records: list[BuyerOrder] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)  # about the file as a whole

    @property
    def schema(self) -> str:
        return "BUYER_ORDER"
