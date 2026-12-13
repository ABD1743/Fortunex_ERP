"""Buyer order / sales-order spreadsheets. Ported from the Hub's ``order_excel_reader.py``.

Works on any sheet with one row per style × colour × size (or style × colour with a quantity
column), e.g. the old ERP's "Sales Order Template" (PARTY, BUYER PO, STYLE_NAME, COLOR, SIZE,
QUANTITY, COST PRICE …). Columns are found by name; rows are grouped into one order per buyer PO
(or order number). Cells arrive as intake stored them: text, dates as ISO ``YYYY-MM-DD``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from fortunex.docintel.model import BuyerOrder, OrderLine, error, line_key, warning
from fortunex.docintel.source import Grid, SourceDocument
from fortunex.docintel.values import (
    COUNTRY,
    is_packing_header,
    is_proforma_title,
    key,
    number,
    parse_date,
)

KEY = "order_sheet"
ACCEPTS = ("SALES_ORDER_EXCEL", "BUYER_PO")
DOC_TYPE = "SALES_ORDER_EXCEL"
BUYER_FORMAT = "ORDER_SHEET"
LABEL = "Order sheet (one row per style, colour and size)"

COLS: dict[str, tuple[str, ...]] = {  # role → header keys
    "po": ("BUYERPO", "PONO", "PONUMBER", "PO#", "PO", "BUYERPONO", "BUYERPONUMBER", "CUSTOMERPO"),
    "order_no": ("ORDERNO", "BUYERORDERNO", "SONO", "ORDERNUMBER"),
    "customer": ("PARTY", "CUSTOMER", "BUYER", "BUYERNAME", "CUSTOMERNAME", "BILLTO"),
    "style": ("STYLENAME", "STYLE", "STYLENO", "STYLENUMBER", "STYLECODE", "ARTICLE", "ARTICLENO"),
    "color": ("COLOR", "COLOUR", "COLORNAME", "COLOURNAME", "COLORWAY", "COLOURWAY"),
    "color_code": ("COLORCODE", "COLOURCODE"),
    "size": ("SIZE", "SIZENAME"),
    "qty": ("QUANTITY", "QTY", "ORDERQTY", "PCS", "ORDERQUANTITY", "QTYPCS"),
    "price": ("COSTPRICE", "PRICE", "UNITPRICE", "FOB", "FOBPRICE", "RATE", "FOB$", "PRICEUSD", "LDP"),
    "order_date": ("ORDERDATE", "PODATE", "BUYERPODATE", "DATE"),
    "ship_date": ("DELIVERYDATE", "SHIPDATE", "EXFACTORYDATE", "ETD", "XFACTORYDATE", "DUEDATE"),
    "season": ("SEASON",),
    "currency": ("CURRENCY", "CUR"),
    "terms_del": ("TERMSDEL", "DELIVERYTERMS", "INCOTERM", "INCOTERMS", "TERMSOFDELIVERY"),
    "terms_pay": ("TERMSPAY", "PAYMENTTERMS", "PAYMENTTERM", "TERMSOFPAYMENT"),
    "ship_mode": ("DISPATCHMODE", "SHIPMODE", "SHIPVIA", "MODE"),
    "country": ("COUNTRY", "DESTINATION", "SHIPTOCOUNTRY"),
    "brand": ("BRANDNAME", "BRAND", "LABEL"),
}
NEED = ("style", "qty")
UPC_KEYS = frozenset({"UPC", "PREPACKUPC", "EAN", "BARCODE", "GTIN", "HARDTAG", "MOTHERSKU"})
DATE_FORMATS = (
    "%Y-%m-%d", "%Y-%m-%d %H:%M", "%d-%b-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d %b %Y", "%d-%b-%y",
)  # fmt: skip
HEADER_SCAN = 40


@dataclass(frozen=True, slots=True)
class _Header:
    row: int
    cols: dict[str, int]


def _find_header(rows: list[list[str]]) -> _Header | None:
    for ri, row in enumerate(rows[:HEADER_SCAN]):
        keys = [key(c) for c in row]
        cols: dict[str, int] = {}
        for role, names in COLS.items():
            for i, k in enumerate(keys):
                if k in names and i not in cols.values():
                    cols[role] = i
                    break
        if all(r in cols for r in NEED) and ("size" in cols or "color" in cols) and len(cols) >= 4:
            # a UPC / SKU barcode list (price tickets, hang tags) has style × colour × size × qty too,
            # but no order number: it is a label file, not an order
            if "po" not in cols and "order_no" not in cols and any(k in UPC_KEYS for k in keys):
                return None
            if is_packing_header(row):  # what was packed, carton by carton, is not an order
                return None
            return _Header(ri, cols)
    return None


def _invoice_title(sheets: tuple[Grid, ...]) -> bool:
    """A factory's commercial invoice has PO, style, size and quantity columns too, but is no order.
    Its title tells: a cell that says only COMMERCIAL INVOICE. A buyer's PROFORMA INVOICE is an order."""
    tops = {c for sheet in sheets for r in sheet.rows[:15] for c in r}
    return any(key(c) == "COMMERCIALINVOICE" for c in tops) and not any(is_proforma_title(c) for c in tops)


def recognises(source: SourceDocument) -> bool:
    return (
        source.is_grid
        and not _invoice_title(source.sheets)
        and any(_find_header(sheet.rows) is not None for sheet in source.sheets)
    )


def _date(text: str) -> date | None:
    value = parse_date(text, DATE_FORMATS)
    if value is None:  # an Excel serial date that was stored as a number
        serial = number(text)
        if serial is not None and 20000 < serial < 80000:
            return date.fromordinal(date(1899, 12, 30).toordinal() + int(serial))
    return value


@dataclass(slots=True)
class _Order:
    order: BuyerOrder
    index: dict[tuple[str, str, float | None], OrderLine]
    no_size: bool = False


def read(source: SourceDocument) -> list[BuyerOrder]:
    orders: dict[str, _Order] = {}
    for sheet in source.sheets:
        header = _find_header(sheet.rows)
        if header is None:
            continue
        c = header.cols

        def g(row: list[str], role: str, c: dict[str, int] = c) -> str:
            return row[c[role]].strip() if role in c and c[role] < len(row) else ""

        for row in sheet.rows[header.row + 1 :]:
            style, qty = g(row, "style"), number(g(row, "qty"))
            if not style or not qty:
                continue
            po_no = g(row, "po") or g(row, "order_no") or f"{style}-{sheet.name}"
            entry = orders.get(po_no)
            if entry is None:
                ship = _date(g(row, "ship_date"))
                country = g(row, "country")
                entry = orders[po_no] = _Order(
                    BuyerOrder(
                        po_number=po_no,
                        buyer_name=g(row, "customer"),
                        bill_to=g(row, "customer"),
                        po_date=_date(g(row, "order_date")),
                        ship_date=ship,
                        delivery_date=ship,
                        payment_terms=g(row, "terms_pay"),
                        delivery_term=g(row, "terms_del").upper()[:3] or None,
                        ship_mode=g(row, "ship_mode"),
                        season=g(row, "season"),
                        currency=g(row, "currency").upper() or None,
                        country=COUNTRY.get(country.upper()),
                        destination=country,
                        brand=g(row, "brand"),
                    ),
                    {},
                )
            color = g(row, "color") or "-"
            code = g(row, "color_code") or color
            price = number(g(row, "price"))
            k = (style.upper(), color.upper(), price)
            line = entry.index.get(k)
            if line is None:
                line = OrderLine(
                    key=line_key(len(entry.order.lines) + 1),
                    style=style,
                    color_code=code,
                    color_name=color,
                    unit_price=price,
                    amount=0.0,
                )
                entry.index[k] = line
                entry.order.lines.append(line)
            size = g(row, "size") or "ONE SIZE"
            entry.no_size = entry.no_size or size == "ONE SIZE"
            line.sizes[size] = line.sizes.get(size, 0) + qty
            line.amount = round((line.amount or 0.0) + qty * (price or 0.0), 4)

    out: list[BuyerOrder] = []
    seen: set[tuple[object, ...]] = set()
    for entry in orders.values():
        order = entry.order
        signature = tuple((ln.style, ln.color_name, tuple(sorted(ln.sizes.items()))) for ln in order.lines)
        if signature in seen:  # the same order copied on another sheet
            continue
        seen.add(signature)
        for ln in order.lines:
            ln.amount = round(ln.amount or 0.0, 2)
            if not ln.unit_price:
                order.checks.append(
                    error(
                        "NO_PRICE",
                        f"Line {ln.key} {ln.style} {ln.color_name}: no price.",
                        f"lines.{ln.key}.unit_price",
                    )
                )
        if not order.po_date:
            order.checks.append(
                warning("NO_ORDER_DATE", "No order date in the file: enter the PO date.", "po_date")
            )
        if entry.no_size:
            order.checks.append(
                warning(
                    "ONE_SIZE",
                    "No sizes found for some rows; ONE SIZE was used: check that the order really has "
                    "no sizes.",
                    "lines",
                )
            )
        if order.ship_date and order.po_date and order.ship_date < order.po_date:
            order.checks.append(
                error(
                    "SHIP_BEFORE_ORDER",
                    f"Ship date {order.ship_date:%d-%b-%Y} is before order date {order.po_date:%d-%b-%Y}.",
                    "ship_date",
                )
            )
        if not order.buyer_name:
            order.checks.append(
                warning("NO_BUYER", "The sheet does not name the buyer: choose it.", "buyer_name")
            )
        out.append(order)
    return out
