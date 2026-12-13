"""Cencosud proforma invoice (Excel). Ported from the Hub's ``cencosud_pi.py``.

One sheet per PI ("PROFORMA INVOICE", "PROFORMA INVOICE #:", a CENCOSUD company), and a RESUMEN
sheet with each PI's totals. One row per style and colour: "Size" holds all the sizes
("34-36-38-40") and "Size 1" … "Size n" the pieces of each, in the same order. The price is text
with a decimal comma ("USD 7,20"). Dates are day first.

Some files come straight from Cencosud's system: their totals are SUM formulas with no saved result.
Then each SUM must cover exactly the lines that were read, and inner packs × inners per carton ×
cartons must give every line's quantity.

The reader opens the workbook itself. The texts intake stored are enough to recognise the file, but
they no longer tell the number 1.128 from the text "1.128" (1,128 pieces), and hold no formulas.

The file has no buyer PO number: the PI number is used, and the reviewer is always asked to check.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fortunex.docintel.model import BuyerOrder, Check, OrderLine, error, line_key, warning
from fortunex.docintel.source import SourceDocument

KEY = "cencosud_pi"
ACCEPTS = ("BUYER_PO",)
DOC_TYPE = "BUYER_PO"
BUYER_FORMAT = "CENCOSUD_PI"
LABEL = "Cencosud proforma invoice (Excel)"

# A PI has a few dozen rows. Reading stops here, so a huge sheet cannot exhaust the worker; a PI cut
# off by the limit loses its total row and is reported as an error.
MAX_ROWS = 5_000
MAX_COLS = 120
TITLE_ROWS, HEADER_ROWS, ADDRESS_ROWS = 20, 30, 15
MAX_SIZES = 20

Rows = Sequence[Sequence[Any]]
Totals = tuple[float | None, float | None]


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def _key(value: Any) -> str:
    return re.sub(r"[^A-Z0-9#]", "", _text(value).upper())


def _is_pi(rows: Rows) -> bool:
    top = [_key(c) for r in rows[:TITLE_ROWS] for c in r]
    return (
        "PROFORMAINVOICE" in top
        and "PROFORMAINVOICE#" in top
        and any(k.startswith("CENCOSUD") for k in top)
        and any(_key(c) == "SIZEBREAKDOWN" for r in rows[:HEADER_ROWS] for c in r)
    )


def recognises(source: SourceDocument) -> bool:
    return source.kind in ("XLSX", "XLS") and any(_is_pi(sheet.rows) for sheet in source.sheets)


def _num(value: Any) -> float | None:
    """A number cell, or text with a decimal comma: "1.128" → 1128, "USD 7,20" → 7.2."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    m = re.fullmatch(r"(?:[A-Z]{3}|\$)?\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?", _text(value).upper())
    return float(f"{m[1].replace('.', '')}.{m[2] or '0'}") if m else None


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(_text(value), "%d-%m-%Y").date()  # noqa: DTZ007 - a calendar date
    except ValueError:
        return None


# --- the workbook ------------------------------------------------------------------------------------
def _xlsx(path: Path, *, formulas: bool = False, only: str | None = None) -> dict[str, list[list[Any]]]:
    from openpyxl import load_workbook

    with open(path, "rb") as f:  # the open file: openpyxl refuses a path without an Excel extension
        wb = load_workbook(f, read_only=True, data_only=not formulas, keep_links=False)
        try:
            return {
                ws.title: [
                    list(r) for r in ws.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLS, values_only=True)
                ]
                for ws in wb.worksheets
                if only is None or ws.title == only
            }
        finally:
            wb.close()


def _xls(path: Path) -> dict[str, list[list[Any]]]:
    import xlrd

    def value(cell: Any) -> Any:
        if cell.ctype == xlrd.XL_CELL_DATE:
            try:
                return xlrd.xldate.xldate_as_datetime(cell.value, wb.datemode)
            except (ValueError, xlrd.xldate.XLDateError):
                return cell.value
        return cell.value if cell.ctype in (xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER) else None

    wb = xlrd.open_workbook(str(path), on_demand=True)
    try:
        return {
            sh.name: [
                [value(sh.cell(r, c)) for c in range(min(sh.ncols, MAX_COLS))]
                for r in range(min(sh.nrows, MAX_ROWS))
            ]
            for sh in wb.sheets()
        }
    finally:
        wb.release_resources()


def read(source: SourceDocument) -> list[BuyerOrder]:
    if source.path is None:
        raise ValueError("The Cencosud reader needs the workbook itself (number cells and formulas).")
    path = source.path
    is_xls = source.kind == "XLS"
    sheets = _xls(path) if is_xls else _xlsx(path)
    summary: dict[str, Totals] = {}
    for rows in sheets.values():
        if rows and rows[0] and _key(rows[0][0]) == "NOMBREPI":
            summary = {_text(r[0]): (_num(r[1]), _num(r[2])) for r in rows[1:] if len(r) > 2 and _text(r[0])}

    def formulas(name: str) -> Rows:  # the formulas of an .xls file cannot be read
        return [] if is_xls else _xlsx(path, formulas=True, only=name).get(name, [])

    return [
        _order(rows, summary, lambda name=name: formulas(name))  # type: ignore[misc]
        for name, rows in sheets.items()
        if _is_pi(rows)
    ]


def _sums(formulas: Rows, row: int, col: int, first: int, last: int) -> bool:
    """Is this total cell the sum of exactly these rows of its own column? (``row`` and ``col``
    count from 0, ``first`` and ``last`` are sheet row numbers.)"""
    from openpyxl.utils import get_column_letter

    try:
        cell = re.sub(r"[\s$]", "", str(formulas[row][col])).upper()
    except IndexError:
        return False
    c = get_column_letter(col + 1)
    return re.fullmatch(rf"=\+?SUM\({c}{first}:{c}{last}\)", cell) is not None


# --- one PI ------------------------------------------------------------------------------------------
def _order(rows: Rows, summary: dict[str, Totals], formulas: Callable[[], Rows]) -> BuyerOrder:
    def after(label: str) -> Any:
        """The first filled cell to the right of a label; nothing when that is the next label."""
        for r in rows:
            for i, c in enumerate(r):
                if _key(c) == label:
                    value = next((x for x in r[i + 1 :] if _text(x)), "")
                    return "" if _text(value).endswith(":") else value
        return ""

    checks: list[Check] = []
    buyer = next(
        (_text(c) for r in rows[:TITLE_ROWS] for c in r if _key(c).startswith("CENCOSUD")),
        "",
    )
    last_shipping = _date(after("LASTSHIPPINGDATE"))
    po = BuyerOrder(
        po_number=_text(after("PROFORMAINVOICE#")),
        buyer_name=buyer,
        bill_to=buyer,
        po_date=_date(after("PROFORMADATE")),
        ship_date=last_shipping,
        delivery_date=last_shipping,
        payment_terms=_text(after("PAYMENTTERM")),
        delivery_term=_text(after("SHIPMENTTERM")).upper()[:3] or None,
        ship_mode=_text(after("TYPEOFTRANSPORT")),
        country="CL" if any("CHILE" in _text(c).upper() for r in rows[:ADDRESS_ROWS] for c in r) else None,
        checks=checks,
    )

    top = next(i for i, r in enumerate(rows[:HEADER_ROWS]) if any(_key(c) == "SIZEBREAKDOWN" for c in r))
    head = [_key(c) for c in rows[top]]

    def column(*names: str) -> int | None:
        return next((i for i, k in enumerate(head) if k in names), None)

    def starts(prefix: str) -> int | None:
        return next((i for i, k in enumerate(head) if k.startswith(prefix)), None)

    c_style, c_color, c_size = column("STYLENO"), column("COLOR"), column("SIZE")
    c_brand, c_qty = column("BRAND"), column("ORDERQUANTITY")
    c_price, c_amount = starts("UNITFOBPRICE"), starts("TOTALFOBAMOUNT")
    per_size = [head.index(f"SIZE{n}") for n in range(1, MAX_SIZES + 1) if f"SIZE{n}" in head]
    if (
        c_style is None
        or c_color is None
        or c_size is None
        or c_brand is None
        or c_qty is None
        or c_price is None
        or c_amount is None
        or not per_size
    ):
        checks.append(error("NO_COLUMNS", "The columns of the order table were not found.", "lines"))
        return po
    box = [starts(w) for w in ("QTYPCSPERINNER", "QTYPCSPERMASTER", "TOTALQTYOFMASTER")]

    currencies: set[str] = set()
    totals: Totals | None = None
    total_row: int | None = None
    row_qty = row_amount = 0.0  # of every row, also of one that could not be read
    all_packed = True  # every line's quantity = inner pack × inners per carton × cartons
    n = 0
    for at, raw in enumerate(rows[top + 1 :], top + 1):
        r = list(raw) + [None] * (len(head) - len(raw))
        style = _text(r[c_style])
        if not style:
            if _num(r[c_qty]) is not None:
                totals = (_num(r[c_qty]), _num(r[c_amount]))
            total_row = at
            break
        n += 1
        names = [s.strip() for s in _text(r[c_size]).split("-") if s.strip()]
        quantities = [_num(r[i]) or 0.0 for i in per_size]
        qty, price, amount = _num(r[c_qty]), _num(r[c_price]), _num(r[c_amount])
        row_qty, row_amount = row_qty + (qty or 0), row_amount + (amount or 0)
        inner, master, cartons = (_num(r[i]) if i is not None else None for i in box)
        all_packed &= bool(inner and master and cartons and abs(inner * master * cartons - (qty or 0)) < 0.01)
        color = _text(r[c_color])
        said = re.match(r"[A-Z]{3}\b", _text(r[c_price]).upper())
        currencies.add(said[0] if said else "USD" if "DOLAR" in head[c_price] else "")
        po.brand = po.brand or _text(r[c_brand])
        if not (color and names and qty and price and amount):
            checks.append(
                error(
                    "LINE_INCOMPLETE",
                    f"Line {n}: colour, sizes, quantity, price or amount not found.",
                    "lines",
                )
            )
            continue
        if any(quantities[len(names) :]) or len(set(names)) != len(names) or len(names) > len(quantities):
            filled = sum(1 for q in quantities if q)
            checks.append(
                error("LINE_SIZES", f"Line {n}: {len(names)} sizes but quantities for {filled}.", "lines")
            )
            continue
        key = line_key(len(po.lines) + 1)
        line = OrderLine(
            key=key,
            style=style,
            color_code=color,
            color_name=color,
            sizes={s: q for s, q in zip(names, quantities, strict=False) if q},
            unit_price=price,
            amount=round(qty * price, 2),
        )
        if abs(line.quantity - qty) > 0.01:
            checks.append(
                error(
                    "LINE_SIZES",
                    f"Line {n}: the sizes add up to {line.quantity:g} but the line says {qty:g}.",
                    f"lines.{key}.sizes",
                )
            )
        if abs(qty * price - amount) > 0.02:
            checks.append(
                error(
                    "LINE_AMOUNT",
                    f"Line {n}: {qty:g} × {price:g} is not {amount:,.2f}.",
                    f"lines.{key}.amount",
                )
            )
        po.lines.append(line)

    po.currency = (currencies.pop() or None) if len(currencies) == 1 else None
    _check_totals(
        po,
        totals,
        summary,
        top,
        total_row,
        columns=(c_qty, c_amount),
        row_sums=(row_qty, row_amount),
        formulas=formulas if n and all_packed else None,
    )
    if not po.lines:
        checks.append(error("NO_LINES", "No order lines found.", "lines"))
    for value, path, name in (
        (po.po_number, "po_number", "PI number"),
        (po.po_date, "po_date", "PI date"),
        (po.ship_date, "ship_date", "last shipping date"),
        (po.currency, "currency", "currency"),
        (po.payment_terms, "payment_terms", "payment term"),
        (po.delivery_term, "delivery_term", "shipment term"),
    ):
        if not value:
            checks.append(error("HEADER_MISSING", f"The {name} was not found.", path))
    checks.append(
        warning(
            "PI_AS_PO",
            "The file has no PO number: the PI number is used as the buyer PO, and the last shipping date "
            "as the ship date. Check both.",
            "po_number",
        )
    )
    return po


def _check_totals(
    po: BuyerOrder,
    totals: Totals | None,
    summary: dict[str, Totals],
    top: int,
    total_row: int | None,
    columns: tuple[int, int],
    row_sums: tuple[float, float],
    formulas: Callable[[], Rows] | None,
) -> None:
    """The PI's own total and the RESUMEN sheet against the lines. ``formulas`` is given only when
    the cartons confirm every line, which a total without a saved result needs."""
    unsaved = False
    if totals is None and total_row is not None and formulas is not None:
        cells = formulas()
        # the lines are sheet rows top + 2 … total_row
        unsaved = all(_sums(cells, total_row, col, top + 2, total_row) for col in columns)
        totals = row_sums if unsaved else None
    if totals is None or totals[0] is None or totals[1] is None:
        po.checks.append(error("NO_TOTALS", "The PI's own total was not found.", "printed_total_amount"))
    else:
        if not unsaved:
            po.printed_total_quantity, po.printed_total_amount = totals[0], round(totals[1], 2)
        if abs(totals[0] - po.total_quantity) > 0.01 or abs(totals[1] - po.total_amount) > 0.02:
            po.checks.append(
                error(
                    "PO_TOTAL",
                    f"Lines add up to {po.total_quantity:g} pcs, {po.total_amount:,.2f} but the PI says "
                    f"{totals[0]:g} pcs, {totals[1]:,.2f}.",
                    "total_amount",
                )
            )
    said = summary.get(po.po_number)
    if said is not None and not (unsaved and said == (None, None)):
        amount, quantity = said
        if quantity != po.total_quantity or abs((amount or 0) - po.total_amount) > 0.02:
            po.checks.append(
                error("SUMMARY_TOTAL", "The RESUMEN sheet has a different total for this PI.", "total_amount")
            )
    if unsaved:
        po.checks.append(
            warning(
                "UNSAVED_TOTALS",
                "The file's totals are formulas with no saved result: the lines were checked against their "
                "cartons instead.",
                "total_amount",
            )
        )
