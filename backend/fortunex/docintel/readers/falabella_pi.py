"""Falabella "PROFORMA INVOICE" (PDF). Ported from the Hub's ``falabella_pi.py`` (``read``).

Issued through Falabella Trading's vendor system: it is the buyer's order. The header names the PI,
brand, customer, delivery date and terms. Then, per style, rows ``<COLOUR>@<SIZE> <price> <qty> PCS
<amount>``, where a long colour name starts on the line before ("DARK" / "BLUE@34/24/4"). Each style
closes with ``Subttl:<style> <qty> PCS <amount>`` and the PI with ``Total : <qty> <amount>``; both
are checked against the lines. Works on the page texts intake stored.
"""

from __future__ import annotations

import re

from fortunex.docintel.model import BuyerOrder, OrderLine, error, line_key, warning
from fortunex.docintel.source import SourceDocument
from fortunex.docintel.values import COUNTRY, parse_date

KEY = "falabella_pi"
ACCEPTS = ("BUYER_PO",)
DOC_TYPE = "BUYER_PO"
BUYER_FORMAT = "FALABELLA_PI"
LABEL = "Falabella proforma invoice (PDF)"

NUM = r"[\d,]+(?:\.\d+)?"
DATE = r"\d{4}-\d{2}-\d{2}"
#: Extra columns (hanger, pack type, HS code) can sit between the size and the price.
ROW = re.compile(rf"(\S+)@(\S+)\s+(?:\S+\s+){{0,8}}?({NUM})\s+({NUM})\s+PCS\s+({NUM})")
STYLE_ROW = re.compile(rf"^(\S+)\s+\S+.*?\b{DATE}\b")
STYLE_NAME = re.compile(rf"Subttl:\s*(.+?)\s+({NUM})\s+PCS\s+({NUM})")
TOTAL = re.compile(rf"^Total\s*:\s*({NUM})\s+({NUM})", re.M)
#: The narrow "Not Applicable" columns beside the colour wrap ("APPLICA" / "BLE"), and the PDF can
#: print two of them without a space ("APPLICAAPPLICA"): none of that is part of a colour name.
NOT_A_COLOUR = re.compile(r"(?:NOT|APPLICA(?:BLE)?|BLE|PCS)+")


def recognises(source: SourceDocument) -> bool:
    text = source.head()
    return (
        source.kind == "PDF"
        and "PROFORMA INVOICE" in text
        and "PI No" in text
        and ("Falabella" in text or "Import REF" in text)
    )


def _n(text: str) -> float:
    return float(text.replace(",", ""))


def _colour_start(line: str, word: str, previous: str) -> str:
    """The part of a wrapped colour name printed on the line before."""
    if line.startswith(f"{word}@"):
        return previous if re.fullmatch(r"[A-Z][A-Z ]*", previous) else ""
    # first row of a style: the colour starts at the end of the line before, possibly followed by
    # numbers ("DARK 1716.0…")
    for token in reversed(previous.split()):
        if re.fullmatch(r"[\d.,]+", token):
            continue
        return token if re.fullmatch(r"[A-Z]{2,}", token) and not NOT_A_COLOUR.fullmatch(token) else ""
    return ""


def read(source: SourceDocument) -> list[BuyerOrder]:
    body = "\n".join(source.pages).split("Compliance Declaration")[0]

    def g(pattern: str) -> str:
        m = re.search(pattern, body)
        return m[1].strip() if m else ""

    customer = g(r"Customer\s*:\s*(.+)")
    destination = g(r"Country of Destination\s*:\s*(.+?)\s+Country Of Origin")
    delivery = parse_date(g(rf"Delivery Date\s*:\s*({DATE})"), ("%Y-%m-%d",))
    po = BuyerOrder(
        po_number=g(r"PI No\s*:\s*(\S+)"),
        buyer_name=customer,
        bill_to=customer,
        po_date=parse_date(g(rf"Issue Date\s*:\s*({DATE})"), ("%Y-%m-%d",)),
        ship_date=delivery,
        delivery_date=delivery,
        currency=g(r"Currency\s*:\s*([A-Z]{3})\b") or None,
        delivery_term=g(r"Sale Term\s*:\s*([A-Z]{3})\b") or None,
        payment_terms=g(r"Payment Term To Vendor\s*:\s*(.+)"),
        ship_mode=g(r"Ship Mode\s*:\s*(\S+)"),
        brand=g(r"Brand\s*:\s*(.+?)\s+Country of Destination"),
        destination=destination,
        country=COUNTRY.get(destination.upper()),
    )

    blocks: list[list[OrderLine]] = [[]]  # the lines of each style, closed by its subtotal
    index: dict[tuple[str, float], OrderLine] = {}
    guessed: dict[int, str] = {}  # line of a style's first row → its colour, when it was wrapped
    rows_of: dict[int, int] = {}
    style = previous = ""
    for raw in body.splitlines():
        line = raw.strip()
        first = STYLE_ROW.match(line)
        if first and "@" in line:
            style = first[1]
        closing = STYLE_NAME.search(line)
        if closing:
            _close_style(po, blocks[-1], closing[1], _n(closing[2]), _n(closing[3]))
            blocks.append([])
            index, style = {}, ""
        for m in ROW.finditer(line):
            word, size, price, qty, amount = m[1], m[2], _n(m[3]), _n(m[4]), _n(m[5])
            start = _colour_start(line, word, previous)
            color = f"{start} {word}".strip()
            item = index.get((color, price))
            if item is None:
                item = OrderLine(
                    key=line_key(len(po.lines) + 1),
                    style=style,
                    color_code=color,
                    color_name=color,
                    unit_price=price,
                    amount=0.0,
                )
                index[(color, price)] = item
                po.lines.append(item)
                blocks[-1].append(item)
            rows_of[id(item)] = rows_of.get(id(item), 0) + 1
            if start and not line.startswith(f"{word}@"):
                guessed[id(item)] = start
            item.sizes[size] = item.sizes.get(size, 0) + qty
            item.amount = round((item.amount or 0) + amount, 2)
        previous = line

    for item in po.lines:
        # In a style's first row the colour's start is taken from the end of a line that holds other
        # columns too. Another row of the same colour confirms it; a single row cannot.
        if id(item) in guessed and rows_of[id(item)] == 1:
            po.checks.append(
                warning(
                    "COLOUR_UNCONFIRMED",
                    f"Line {item.key} {item.style}: check that the colour is {item.color_name!r}; "
                    f"{guessed[id(item)]!r} was read from a wrapped line.",
                    f"lines.{item.key}.color_name",
                )
            )
    if blocks[-1]:
        po.checks.append(error("NO_SUBTOTAL", f"Style {style or '?'}: its subtotal was not found.", "lines"))
    total = TOTAL.search(body)
    if total is None:
        po.checks.append(error("NO_TOTALS", "The PI's own total was not found.", "printed_total_amount"))
    else:
        po.printed_total_quantity, po.printed_total_amount = _n(total[1]), _n(total[2])
        if (
            abs(po.printed_total_quantity - po.total_quantity) > 0.5
            or abs(po.printed_total_amount - po.total_amount) > 0.05
        ):
            po.checks.append(
                error(
                    "PO_TOTAL",
                    f"Lines add up to {po.total_quantity:g} pcs, {po.total_amount:,.2f} but the PI says "
                    f"{total[1]} pcs, {total[2]}.",
                    "total_amount",
                )
            )
    if not po.lines:
        po.checks.append(error("NO_LINES", "No colour and size lines found.", "lines"))
    return [po]


def _close_style(po: BuyerOrder, lines: list[OrderLine], name: str, qty: float, amount: float) -> None:
    """The subtotal row prints the whole style name; a name with spaces is cut at the first one in
    the style's own row."""
    for line in lines:
        line.style = name
    got_qty = sum(line.quantity for line in lines)
    got_amount = round(sum(line.amount or 0 for line in lines), 2)
    if abs(got_qty - qty) > 0.5 or abs(got_amount - amount) > 0.05:
        po.checks.append(
            error(
                "STYLE_TOTAL",
                f"Style {name}: lines add up to {got_qty:g} pcs, {got_amount:,.2f} but its subtotal says "
                f"{qty:g} pcs, {amount:,.2f}.",
                "lines",
            )
        )
