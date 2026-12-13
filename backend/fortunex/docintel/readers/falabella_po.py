"""Falabella "Purchase Order" print from the vendor portal (PDF). Ported from the Hub's
``falabella_pi.py`` (``read_po``).

Each block is one delivery of the PO, with its own ``Total Quantity`` and ``Total Amount``; a long
block goes on over the next page, which repeats the header without the totals. Rows are ``<n>
<COLOUR>@<SIZE> <price> <qty> <amount> <retail price> <barcode> <delivery date>``. With several
deliveries each becomes an order ``<order no>/<n>``. Works on the page texts intake stored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from fortunex.docintel.model import BuyerOrder, OrderLine, error, line_key, warning
from fortunex.docintel.source import SourceDocument
from fortunex.docintel.values import COUNTRY, parse_date

KEY = "falabella_po"
ACCEPTS = ("BUYER_PO",)
DOC_TYPE = "BUYER_PO"
BUYER_FORMAT = "FALABELLA_PO"
LABEL = "Falabella purchase order (vendor portal PDF)"

NUM = r"[\d,]+(?:\.\d+)?"
ROW = re.compile(
    rf"^\d+\s+(.+?)@(\S+)\s+({NUM})\s+({NUM})\s+({NUM})\s+{NUM}\s+\d{{8,14}}\s+(\d{{2}}/\d{{2}}/\d{{4}})"
)


@dataclass(slots=True)
class _Delivery:
    """One block of the print."""

    order_no: str
    po: BuyerOrder
    style: str
    index: dict[tuple[str, float], OrderLine] = field(default_factory=dict)
    dates: set[date] = field(default_factory=set)

    @property
    def is_open(self) -> bool:
        """Fewer pieces read than the block says: the rest is on the next page."""
        said = self.po.printed_total_quantity
        return said is not None and self.po.total_quantity < said - 0.5


def recognises(source: SourceDocument) -> bool:
    text = source.head()
    return (
        source.kind == "PDF"
        and text.lstrip().startswith("Purchase Order")
        and "FALABELLA TRADING" in text.upper()
        and "Order No.:" in text
    )


def _n(text: str) -> float:
    return float(text.replace(",", ""))


def _find(pattern: str, page: str) -> str:
    m = re.search(pattern, page)
    return m[1].strip() if m else ""


def _start(page: str, order_no: str) -> _Delivery:
    customer = _find(r"Customer Name:\s*(.+?)\s+Order No", page)
    country = _find(r"Ship To Country:\s*(.+?)\s+Customer Name", page)
    quantity = _find(r"Total Quantity:\s*([\d,]+)", page)
    amount = _find(r"Total Amount:\s*([\d,.]+)", page)
    price = re.search(r"\b(FOB)\s+Price\s*\(([A-Z]{3})\)", page)
    po = BuyerOrder(
        po_number=order_no,
        buyer_name=customer,
        bill_to=customer,
        currency=price[2] if price else None,
        delivery_term=price[1] if price else None,
        payment_terms=_find(r"Payment Terms:\s*(.+?)(?:\s+Buyer Name|$)", page),
        season=_find(r"Customer Season Code:\s*(\S+)", page),
        brand=_find(r"Final Brand:\s*(.+?)\s+Product Season Code", page),
        destination=country,
        country=COUNTRY.get(country.upper()),
        printed_total_quantity=_n(quantity) if quantity else None,
        printed_total_amount=_n(amount) if amount else None,
    )
    return _Delivery(order_no, po, _find(r"Style No\.:\s*(.+?)\s+Sleeve Type", page))


def read(source: SourceDocument) -> list[BuyerOrder]:
    found: list[_Delivery] = []
    for page in source.pages:
        order_no = _find(r"Order No\.:\s*(\S+)", page)
        rows = [m for m in (ROW.match(line.strip()) for line in page.splitlines()) if m]
        if not order_no or not rows:
            continue
        last = found[-1] if found else None
        own_total = _find(r"Total Quantity:\s*([\d,]+)", page)
        if last and last.is_open and last.order_no == order_no and (
            not own_total or _n(own_total) == last.po.printed_total_quantity
        ):  # fmt: skip
            delivery = last  # the block goes on over this page
        else:
            delivery = _start(page, order_no)
            found.append(delivery)
        for m in rows:
            _add(delivery, m)
    return [_finish(d, n, len(found)) for n, d in enumerate(found, start=1)]


def _add(delivery: _Delivery, m: re.Match[str]) -> None:
    color, size, price, qty, amount = m[1], m[2], _n(m[3]), _n(m[4]), _n(m[5])
    day = parse_date(m[6], ("%d/%m/%Y",))
    if day:
        delivery.dates.add(day)
    line = delivery.index.get((color, price))
    if line is None:
        line = OrderLine(
            key=line_key(len(delivery.po.lines) + 1),
            style=delivery.style,
            color_code=color,
            color_name=color,
            unit_price=price,
            amount=0.0,
        )
        delivery.index[(color, price)] = line
        delivery.po.lines.append(line)
    line.sizes[size] = line.sizes.get(size, 0) + qty
    line.amount = round((line.amount or 0) + amount, 2)


def _finish(delivery: _Delivery, n: int, of: int) -> BuyerOrder:
    po, checks = delivery.po, delivery.po.checks
    for line in po.lines:  # the rows are printed in no size order
        line.sizes = dict(sorted(line.sizes.items(), key=lambda item: _size_order(item[0])))
    po.ship_date = po.delivery_date = min(delivery.dates, default=None)
    if len(delivery.dates) > 1:
        checks.append(
            warning(
                "SEVERAL_DATES",
                f"The lines have {len(delivery.dates)} delivery dates; the earliest is the ship date.",
                "ship_date",
            )
        )
    if of > 1:
        po.po_number = f"{delivery.order_no}/{n}"
        checks.append(
            warning(
                "DELIVERY_NUMBER",
                f"Delivery {n} of {of} of PO {delivery.order_no}: the number after the slash was added here.",
                "po_number",
            )
        )
    if po.printed_total_quantity is None or po.printed_total_amount is None:
        checks.append(error("NO_TOTALS", "The PO's own totals were not found.", "printed_total_amount"))
    else:
        if abs(po.printed_total_quantity - po.total_quantity) > 0.5:
            checks.append(
                error(
                    "QTY_TOTAL",
                    f"Lines add up to {po.total_quantity:g} pcs but the PO says "
                    f"{po.printed_total_quantity:,.0f}.",
                    "total_quantity",
                )
            )
        if abs(po.printed_total_amount - po.total_amount) > 0.05:
            checks.append(
                error(
                    "AMOUNT_TOTAL",
                    f"Lines add up to {po.total_amount:,.2f} but the PO says {po.printed_total_amount:,.2f}.",
                    "total_amount",
                )
            )
    checks.append(
        warning(
            "PI_IS_THE_ORDER",
            "Falabella also sends a proforma invoice (PI) for each delivery, with the issue date and the "
            "full payment term. If it is here too, use the PI and reject this draft, so the order is not "
            "entered twice.",
            "po_number",
        )
    )
    return po


def _size_order(size: str) -> tuple[int, float, str]:
    """Numeric sizes by value (``34/24/4`` by 34), the rest as printed after them."""
    number = re.match(r"\d+", size)
    return (0, float(number[0]), size) if number else (1, 0.0, "")
