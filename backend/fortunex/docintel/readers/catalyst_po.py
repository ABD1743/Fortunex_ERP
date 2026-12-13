"""Catalyst Creative Group "F.G. PURCHASE ORDER" PDFs (Walmart / Catalyst programmes).

Ported from the Hub's ``po_reader.py``. The quantities are placed under printed size labels, so the
reader needs word positions from the PDF itself (``SourceDocument.path``); recognition works on the
stored page text.

Rules (from the Hub's PO-to-ERP skill):

* ``Pxx`` pack lines: Qty = cartons → pieces = cartons × xx; unit price = carton price / xx.
* Size-scale lines: the per-size quantities are pieces; the price is per piece.
* Every line is checked: size quantities = line quantity, quantity × price = line amount; the PO's
  printed grand total is checked against the lines.
"""

from __future__ import annotations

import re
from typing import Any

from fortunex.docintel.model import BuyerOrder, Check, OrderLine, error, line_key, warning
from fortunex.docintel.source import SourceDocument
from fortunex.docintel.values import number, parse_date

KEY = "catalyst_po"
ACCEPTS = ("BUYER_PO",)
DOC_TYPE = "BUYER_PO"
BUYER_FORMAT = "CATALYST_FG_PO"
LABEL = "Catalyst Creative Group F.G. purchase order (PDF)"

STYLE_RE = re.compile(r"^[A-Z]{2}\d{5,}[A-Z0-9]*$")
SHIP_VIAS = ["OCEAN", "AIR", "SEA", "TRUCK", "COURIER", "RAIL"]
SIZE_TOKEN = re.compile(r"\d{1,4}(?:/\d{1,2})?|P\d{2}|[XSML]{1,4}|\d?X+L")
DATE_FORMATS = ("%m/%d/%y", "%m/%d/%Y")
Word = dict[str, Any]


def _is_po_page(text: str) -> bool:
    return ("PURCHASE ORDER P.O." in text.replace("F.G. ", "") or "P.O. #" in text) and (
        "Style" in text and "Size Scale" in text
    )


def recognises(source: SourceDocument) -> bool:
    return source.kind == "PDF" and any(_is_po_page(page) for page in source.pages[:3])


def _date(text: str) -> Any:
    return parse_date(text, DATE_FORMATS)


def _size_label(token: str) -> str:
    """'1012' → '10/12', '1416' → '14/16' (slashes lost in the PDF text layer)."""
    if re.fullmatch(r"\d{4}", token) and int(token[:2]) < int(token[2:]) <= int(token[:2]) + 4:
        return f"{token[:2]}/{token[2:]}"
    return token


def _group(words: list[Word]) -> list[list[Word]]:
    """Words grouped into printed rows; the words of one row can be about 1 point apart."""
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if rows and w["top"] - rows[-1][0]["top"] <= 3:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w["x0"]) for r in rows]


def _header(page_text: str, table: list[list[str | None]]) -> dict[str, Any]:
    h: dict[str, Any] = {}
    m = re.search(r"P\.O\.\s*#\s*(\S+)", page_text)
    h["po"] = m.group(1) if m else ""
    m = re.search(r"DATE:\s*(\d{1,2}/\d{1,2}/\d{2,4})", page_text)
    h["po_date"] = _date(m.group(1)) if m else None
    m = re.search(r"CUST:\s*(.+)", page_text)
    h["customer"] = m.group(1).strip() if m else ""
    m = re.search(r"Bill To:\s*(.+?)(?:\s{2,}|This P\.O|$)", page_text)
    h["bill_to"] = m.group(1).strip() if m else ""
    h.update(terms="", ship_via="", season="", etd=None, eta=None, due=None)
    # terms row (cells overlap: 'NET 85 FROM BOL D' + 'ATOECEAN')
    hdr = next((r for r in table if r and (r[0] or "").strip() == "Terms"), None)
    val = table[table.index(hdr) + 1] if hdr and table.index(hdr) + 1 < len(table) else None
    if hdr and val:
        cells = [(c or "").strip() for c in val]
        names = [(c or "").strip() for c in hdr]
        raw = (cells[0] + cells[names.index("Ship Via")] if "Ship Via" in names else cells[0]).replace(
            "\n", " "
        )
        via = next((v for v in SHIP_VIAS if v[1:] in raw.upper()), "")
        terms = raw
        if via:
            cut = raw.upper().rfind(via[1:]) - 1
            terms = raw[: max(cut, 0)]
        if re.search(r"BOL\s*D", terms):
            terms = re.sub(r"\s*D\s*A\s*T\s*O?\s*E?\s*$", " DATE", terms)
        h["terms"], h["ship_via"] = terms.strip(), via

        def get(name: str) -> str:
            return cells[names.index(name)] if name in names and names.index(name) < len(cells) else ""

        h["season"] = get("Season")
        h["etd"] = _date(get("ETD Date"))
        h["eta"] = _date(get("ETA Port Date"))
        due = next((c for c in reversed(cells) if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", c)), "")
        h["due"] = _date(due)
    m = re.search(r"PACK\s+(\d+)\s*PCS PER CARTON", page_text, re.I)
    h["pack_note"] = int(m.group(1)) if m else None
    return h


def _lines(rows: list[list[Word]]) -> list[dict[str, Any]]:
    """Style blocks on one PO page, read by word position."""
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    sizes_hdr: list[Word] | None = None
    for r in rows:
        first = r[0]["text"]
        if STYLE_RE.match(first):
            cur = {
                "style": first,
                "color_code": r[1]["text"] if len(r) > 1 else "",
                "description": " ".join(w["text"] for w in r[2:]),
            }
            sizes_hdr = None
            continue
        if cur is None:
            continue
        tokens = [w["text"] for w in r]
        if re.fullmatch(r"\d{3}-\d", first):  # quantity row: '001-0 XX 12 24 ... 96 4.25 408.00'
            nums = [w for w in r[1:] if number(w["text"]) is not None]
            if len(nums) < 3:
                continue
            per_size, (qty_w, price_w, amt_w) = nums[:-3], nums[-3:]
            sizes: dict[str, float] = {}
            if sizes_hdr:
                for w in per_size:  # match each quantity to the nearest size label

                    def distance(h: Word, w: Word = w) -> float:
                        return abs((h["x0"] + h["x1"]) / 2 - (w["x0"] + w["x1"]) / 2)

                    label = _size_label(min(sizes_hdr, key=distance)["text"])
                    sizes[label] = sizes.get(label, 0) + (number(w["text"]) or 0)
            cur.update(
                line_no=first,
                qty=number(qty_w["text"]) or 0.0,
                price=number(price_w["text"]) or 0.0,
                amount=number(amt_w["text"]) or 0.0,
                sizes=sizes,
            )
            out.append(cur)
            cur, sizes_hdr = None, None
        elif all(SIZE_TOKEN.fullmatch(t) for t in tokens):
            sizes_hdr = r  # size-scale row or 'P22' pack row
    return out


def read(source: SourceDocument) -> list[BuyerOrder]:
    if source.path is None:
        raise ValueError("The Catalyst reader needs the PDF file itself (word positions).")
    import pdfplumber

    pos: dict[str, dict[str, Any]] = {}
    with pdfplumber.open(source.path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if not _is_po_page(text):
                page.close()
                continue
            tables = page.extract_tables()
            table = next((t for t in tables if t and t[0] and (t[0][0] or "").strip() == "Terms"), [])
            h = _header(text, table)
            po = pos.setdefault(h["po"], {**h, "lines": [], "printed_total": None})
            po["lines"].extend(_lines(_group(page.extract_words(keep_blank_chars=False, x_tolerance=1.5))))
            m = re.search(r"TOTAL:\s*\n?\s*([\d,]+)\s+([\d,]+\.\d{2})", text)
            if m:
                po["printed_total"] = (number(m.group(1)), number(m.group(2)))
            page.close()
    return [_order(po) for po in pos.values()]


def _order(po: dict[str, Any]) -> BuyerOrder:
    checks: list[Check] = []
    off = 0.0
    lines: list[OrderLine] = []
    descs = [re.sub(r"^ASST\s+", "", ln["description"]).split() for ln in po["lines"]]
    common = 0  # colour name = description minus the product words shared by every line
    if len({" ".join(d) for d in descs}) > 1:
        while all(len(d) > common for d in descs) and len({d[common] for d in descs}) == 1:
            common += 1
    for n, (ln, words) in enumerate(zip(po["lines"], descs, strict=True), start=1):
        key = line_key(n)
        path = f"lines.{key}"
        line = OrderLine(
            key=key,
            style=ln["style"],
            color_code=ln["color_code"],
            color_name=" ".join(words[common:]) if common else " ".join(words[-2:]),
            description=ln["description"],
            amount=ln["amount"],
        )
        packs = [k for k in ln["sizes"] if re.fullmatch(r"P(\d{2})", k)]
        if packs:  # Pxx pack line: qty = cartons
            pack = int(packs[0][1:])
            line.pack_size, line.cartons, line.carton_price = pack, ln["qty"], ln["price"]
            line.sizes = {packs[0]: ln["qty"] * pack}
            line.unit_price = round(ln["price"] / pack, 4)
        else:
            line.sizes, line.unit_price = dict(ln["sizes"]), ln["price"]
            if abs(sum(ln["sizes"].values()) - ln["qty"]) > 0.01:
                checks.append(
                    error(
                        "LINE_SIZES",
                        f"{ln['style']}: size quantities {sum(ln['sizes'].values()):g} ≠ line qty "
                        f"{ln['qty']:g}.",
                        f"{path}.sizes",
                    )
                )
        if abs(ln["qty"] * ln["price"] - ln["amount"]) > 0.02:
            checks.append(
                error(
                    "LINE_AMOUNT",
                    f"{ln['style']}: {ln['qty']:g} × {ln['price']} ≠ {ln['amount']}.",
                    f"{path}.amount",
                )
            )
        pcs = line.quantity
        unit = line.unit_price or 0.0
        if line.pack_size:  # carton price / pieces, kept to 4 decimals: only that rounding may differ
            diff = pcs * unit - ln["amount"]
            if abs(diff) > pcs * 0.00005 + 0.02:
                checks.append(
                    error(
                        "LINE_PRICE",
                        f"{ln['style']}: pcs × unit price {pcs * unit:.2f} ≠ {ln['amount']}.",
                        path,
                    )
                )
            off += diff
        elif abs(pcs * unit - ln["amount"]) > 0.05:
            checks.append(
                error(
                    "LINE_PRICE", f"{ln['style']}: pcs × unit price {pcs * unit:.2f} ≠ {ln['amount']}.", path
                )
            )
        lines.append(line)

    order = BuyerOrder(
        po_number=po["po"],
        buyer_name=po["customer"] or po["bill_to"],
        bill_to=po["bill_to"],
        po_date=po["po_date"],
        ship_date=po["etd"],
        delivery_date=po["due"],
        eta=po["eta"],
        currency="USD",
        payment_terms=po["terms"],
        ship_mode=po["ship_via"],
        season=po["season"],
        lines=lines,
        checks=checks,
    )
    printed = po["printed_total"]
    printed_qty = sum(ln["qty"] for ln in po["lines"])
    if printed:
        order.printed_total_amount = printed[1]
        if not any(line.pack_size for line in lines):  # the printed quantity counts cartons on pack lines
            order.printed_total_quantity = printed[0]
        if abs((printed[0] or 0) - printed_qty) > 0.01 or abs((printed[1] or 0) - order.total_amount) > 0.05:
            checks.append(
                error(
                    "PO_TOTAL",
                    f"PO total printed {printed[0]:g} / {printed[1]:,.2f} ≠ lines {printed_qty:g} / "
                    f"{order.total_amount:,.2f}.",
                    "total_amount",
                )
            )
    else:
        checks.append(
            error(
                "NO_TOTALS",
                "PO grand total not found on the last page; the lines could not be cross-checked.",
                "printed_total_amount",
            )
        )
    if abs(off) > 0.05:
        checks.append(
            warning(
                "PRICE_ROUNDING",
                f"Prices per piece are rounded to 4 decimals, so the ERP total can differ from the PO's "
                f"{order.total_amount:,.2f} by {abs(off):,.2f}: check.",
                "total_amount",
            )
        )
    if not po["po"]:
        checks.append(error("NO_PO_NUMBER", "The P.O. # was not found.", "po_number"))
    return order
