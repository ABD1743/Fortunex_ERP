"""Wal-Mart "IMPORT PURCHASE ORDER" (Retail Link .rtf). Ported from the Hub's ``walmart_po.py``.

Read by rules, not by a model: the layout is fixed, and the quantities are never printed as plain
order lines.

Each page starts ``Purchase Order: <no> WAL-MART INC. USA Page: n``; one file can hold several POs.
Page 1 has the PO's own totals: ``<destination> <ship date> <cartons> <pieces> <cbm> <kgs> <net
first cost> <retail> USD``. Then one block per pack: ``Pack Description``, ``NET FIRST COST``,
``Qty (ea): <pieces per carton>``, ``Total Cartons per Line: <n>`` and the rows ``<COLOR> <SIZE>
<pieces> <item nbr> <upc>`` of one pack. Pieces ordered = pieces per carton × cartons.

Wal-Mart Canada (WAL-MART CANADA CORP.) has the same layout with two currencies: the totals are two
lines (CND, then USD), each pack's costs are ``<USD> <CND>``, and an item row has one more number.
The order is in USD, and both currencies must agree with the PO's totals. Any other Wal-Mart company
is an error, never taken as one of these two.

``TOTAL QUANTITY : 43886/PCS`` in the comments is the whole programme over many POs, never this
PO's total. The comments also give the colour names the ERP uses
(``COLOR : POWER RED_ CREAM 100 HEART - 23942/PCS & ...``).
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import PurePath

from fortunex.docintel.model import BuyerOrder, Check, OrderLine, error, line_key, warning
from fortunex.docintel.source import SourceDocument
from fortunex.docintel.values import parse_date

KEY = "walmart_po"
ACCEPTS = ("BUYER_PO",)
DOC_TYPE = "BUYER_PO"
BUYER_FORMAT = "WALMART_IMPORT_PO"
LABEL = "Wal-Mart import PO (Retail Link .rtf)"

NUM = r"[\d,]+(?:\.\d+)?"
USA, CANADA = "WAL-MART INC. USA", "WAL-MART CANADA CORP."
PAGE = re.compile(r"^Purchase Order:\s*(\d+)\s+(WAL-MART\b.*?)\s+Page:\s*\d+", re.M)
TOTAL = re.compile(
    rf"^(\S.*?)\s+(\d{{2}}/\d{{2}}/\d{{4}})\s+({NUM})\s+({NUM})\s+({NUM})\s+({NUM})"
    rf"\s+({NUM})\s+({NUM})\s+([A-Z]{{3}})\s*$",
    re.M,
)
ITEM = re.compile(r"^(\S+)\s+(\S+)\s+([\d,]+)\s+\d{6,}\s+\d{11,14}\s*$", re.M)
DATE = r"\d{2}/\d{2}/\d{4}"
CA_TOTAL = re.compile(
    rf"^(\S.*?)\s+({DATE})\s+({NUM})\s+({NUM})\s+{NUM}\s+{NUM}\s+({NUM})\s+{NUM}\s+{NUM}\s+-?{NUM}\s*CND\s*\n"
    rf"{DATE}\s+{NUM}\(feet\)\s+({NUM})\s+{NUM}\s+{NUM}\s+-?{NUM}\s*USD\s*$",
    re.M,
)
CA_ITEM = re.compile(r"^(\S.*?)\s+(\S+)\s+([\d,]+)\s+\d{6,}\s+\d{6,}\s+\d{11,14}\s*$", re.M)
CA_SIZES = {"S/P": "S", "M/M": "M", "L/G": "L", "XL/TG": "XL"}  # only for the order of the sizes
SIZE_ORDER = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL", "0X", "1X", "2X", "3X", "4X", "5X"]


def _text(source: SourceDocument) -> str:
    return "\n".join(source.pages)


def recognises(source: SourceDocument) -> bool:
    head = _text(source)[:3000]
    return "IMPORT PURCHASE ORDER" in head and bool(PAGE.search(head))


def _n(text: str) -> float:
    return float(str(text).replace(",", ""))


def _d(text: str) -> date | None:
    return parse_date(text, ("%m/%d/%Y",))


def _letters(text: str) -> str:
    return re.sub(r"[^A-Z]", "", text.upper())


def _abbreviates(code: str, name: str) -> bool:
    """PORECA ← POWER RED CREAM…: the code's letters appear in the name in the same order."""
    letters = iter(_letters(name))
    return bool(_letters(code)) and all(ch in letters for ch in _letters(code))


def color_names(codes: list[str], text: str) -> dict[str, str]:
    """{code: full name from the COLOR comment}, only when every code fits exactly one name and no
    name is used twice."""
    names: list[str] = []
    for m in re.finditer(r"^COLOR\s*:\s*(.+/PCS.*)$", text, re.M):
        for part in m.group(1).split("&"):
            name = re.sub(r"\s*-\s*[\d,]+\s*/\s*PCS.*$", "", part).strip()
            if name and name not in names:
                names.append(name)
    out: dict[str, str] = {}
    for code in codes:
        fits = [n for n in names if _abbreviates(code, n)]
        if len(fits) != 1:
            return {}
        out[code] = fits[0]
    return out if len(set(out.values())) == len(out) else {}


def pack_color(block: str, code: str) -> str:
    """The full colour name that ends a Canada pack description, only if the item's own colour
    starts it. '' = not sure."""
    m = re.search(r"^Pack Description:\s*(.+?)\s+SUBCLASS/", block, re.M)
    p = re.search(r"^Product Desc1:\s*(.+?)\s+FIRST COST\b", block, re.M)
    if not (m and p and m[1].startswith(p[1])):
        return ""
    name = m[1][len(p[1]) :].strip(" _-")
    said = code.split("-", 1)[-1].strip()
    return name if said and name.upper().startswith(said.upper()) else ""


def read(source: SourceDocument) -> list[BuyerOrder]:
    text = _text(source)
    pages: dict[tuple[str, str], list[str]] = {}
    starts = list(PAGE.finditer(text))
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        pages.setdefault((m.group(1), m.group(2)), []).append(text[m.start() : end])
    orders = [_read_one(no, "\n".join(body), buyer) for (no, buyer), body in pages.items()]
    named = re.findall(r"(?<!\d)\d{10}(?!\d)", PurePath(source.name).name)
    if named and not set(named) & {po.po_number for po in orders}:
        for po in orders:  # the buyer's file for that PO was saved over or mixed up
            po.checks.append(
                warning(
                    "FILE_NAME_PO",
                    f"The file name says PO {', '.join(named)} but the file holds PO {po.po_number}: "
                    "find the right file for the PO in the name.",
                    "po_number",
                )
            )
    return orders


def _read_one(no: str, body: str, buyer: str = USA) -> BuyerOrder:
    canada = buyer == CANADA

    def g(pattern: str) -> str:
        m = re.search(pattern, body, re.M)
        return m[1].strip() if m else ""

    checks: list[Check] = []
    if buyer not in (USA, CANADA):
        checks.append(
            error(
                "UNSUPPORTED_COMPANY",
                f"{buyer}: only Wal-Mart USA and Canada POs can be read; enter it by hand.",
            )
        )
    # destination, ship date, cartons, pieces, net first cost, currency (, the same total in CND)
    totals = (
        [(dest, at, ctn, pcs, usd, "USD", cnd) for dest, at, ctn, pcs, cnd, usd in CA_TOTAL.findall(body)]
        if canada
        else [(t[0], t[1], t[2], t[3], t[6], t[8], "") for t in TOTAL.findall(body)]
    )
    rate = g(r"Exchange Rate:\s*([\d.]+)\s+Bid Currency:\s*USD\b") if canada else ""
    if canada and not rate:
        checks.append(error("NO_BID_CURRENCY", "The PO does not say its bid currency is USD.", "currency"))
    ship = _d(totals[0][1]) if totals else None
    days = g(r"Net Days Due:\s*(\d+)")
    terms = g(r"Payment Method:\s*(.+?)\s+Business Format")
    po = BuyerOrder(
        po_number=no,
        buyer_name=buyer,
        bill_to=buyer,
        po_date=_d(g(r"Create Date:\s*(\S+)")),
        ship_date=ship,
        delivery_date=ship,
        payment_terms=terms + (f", {days} days" if terms and days else ""),
        delivery_term=g(r"Incoterm:\s*([A-Z]{3})\b") or None,
        currency=totals[0][5] if totals else "USD",
        season=g(r"Season:\s*(\w+)"),
        country="CA" if canada else "US",
        destination=totals[0][0] if totals else "",
        checks=checks,
    )

    cartons, cnd_total = 0.0, 0.0
    first_costs: set[tuple[str, str]] = set()
    lines: dict[tuple[str, str, float], dict[str, float]] = {}
    full: dict[str, set[str]] = {}
    blocks = re.split(r"^(?=Pack Description:)", body, flags=re.M)[1:]
    for n, b in enumerate(blocks, 1):

        def f(pattern: str, block: str = b) -> str:
            m = re.search(pattern, block, re.M)
            return m[1].strip() if m else ""

        ctn, ea, price = (
            f(rf"^Total Cartons per Line:\s*({NUM})"),
            f(rf"^Qty \(ea\):\s*({NUM})"),
            f(rf"^NET FIRST COST\s+({NUM})"),
        )
        style, kind = f(r"^Vendor Stock:\s*(\S+)"), f(r"^Assortment Ind:\s*(.+)")
        items = (CA_ITEM if canada else ITEM).findall(b)
        if not (ctn and ea and price and style and items):
            checks.append(
                error(
                    "PACK_INCOMPLETE", f"Pack {n}: cartons, pieces, cost, style or sizes not found.", "lines"
                )
            )
            continue
        cnd = ""
        if canada:
            cnd = f(rf"^NET FIRST COST\s+{NUM}\s+({NUM})\s*$")
            if not (
                cnd
                and rate
                and re.search(r"^Pack Description:.*\bUSD\s+CND\s*$", b, re.M)
                and abs(_n(price) * _n(rate) - _n(cnd)) < 0.001
            ):
                checks.append(
                    error(
                        "PACK_RATE",
                        f"Pack {n}: the USD and CND costs do not fit the PO's exchange rate.",
                        "lines",
                    )
                )
                continue
            odd = [s for _, s, _ in items if s not in CA_SIZES and s not in SIZE_ORDER]
            if odd:
                checks.append(error("UNKNOWN_SIZE", f"Pack {n}: {odd[0]} is not a known size.", "lines"))
                continue
        in_pack = sum(_n(q) for _, _, q in items)
        single = kind.startswith("Single Item Pack") and len(items) == 1
        if not in_pack or (not single and abs(in_pack - _n(ea)) > 0.001) or _n(ea) % in_pack:
            checks.append(
                error(
                    "PACK_SIZES", f"Pack {n}: sizes add up to {in_pack:g} but the carton holds {ea}.", "lines"
                )
            )
            continue
        times = _n(ea) / in_pack  # 1 for an assortment; 12 for "1 piece, 12 in the carton"
        cartons += _n(ctn)
        cnd_total += _n(ea) * _n(ctn) * _n(cnd) if canada else 0
        fc = f(rf"(?<!NET )\bFIRST COST\s+({NUM})")
        if fc:
            first_costs.add((fc, price))
        for color, size, q in items:
            full.setdefault(color, set()).add(pack_color(b, color) if canada else "")
            sizes = lines.setdefault((style, color, _n(price)), {})
            sizes[size] = sizes.get(size, 0) + _n(q) * times * _n(ctn)

    if canada:
        names = {c: next(iter(v)) for c, v in full.items() if len(v) == 1 and "" not in v}
    else:
        names = color_names(list(dict.fromkeys(k[1] for k in lines)), body)

    def place(size: str) -> int:
        size = CA_SIZES.get(size, size)
        return SIZE_ORDER.index(size) if size in SIZE_ORDER else len(SIZE_ORDER)

    for (style, color, price_each), sizes in lines.items():
        ordered = {s: sizes[s] for s in sorted(sizes, key=place)}
        po.lines.append(
            OrderLine(
                key=line_key(len(po.lines) + 1),
                style=style,
                color_code=color,
                color_name=names.get(color, color),
                sizes=ordered,
                unit_price=price_each,
                amount=round(sum(ordered.values()) * price_each, 2),
            )
        )

    if not totals:
        checks.append(error("NO_TOTALS", "The PO's own totals were not found.", "printed_total_amount"))
    elif len(totals) > 1:
        checks.append(
            error(
                "MULTI_DELIVERY",
                f"{len(totals)} deliveries in one PO are not supported yet; enter it by hand.",
            )
        )
    else:
        _, _, t_ctn, t_pcs, t_amt, _, t_cnd = totals[0]
        po.printed_total_quantity, po.printed_total_amount = _n(t_pcs), _n(t_amt)
        if canada and abs(_n(t_cnd) - cnd_total) > 0.05:
            checks.append(
                error(
                    "CND_TOTAL",
                    f"Packs add up to CND {cnd_total:,.2f} but the PO says {t_cnd}.",
                    "total_amount",
                )
            )
        if abs(_n(t_ctn) - cartons) > 0.5:
            checks.append(
                error("CARTON_TOTAL", f"Packs add up to {cartons:g} cartons but the PO says {t_ctn}.")
            )
        if abs(_n(t_pcs) - po.total_quantity) > 0.5:
            checks.append(
                error(
                    "QTY_TOTAL",
                    f"Lines add up to {po.total_quantity:g} pcs but the PO says {t_pcs}.",
                    "total_quantity",
                )
            )
        if abs(_n(t_amt) - po.total_amount) > 0.05:
            checks.append(
                error(
                    "AMOUNT_TOTAL",
                    f"Lines add up to {po.total_amount:,.2f} but the PO says {t_amt}.",
                    "total_amount",
                )
            )
    status = g(r"^Status:\s*(\S+)")
    if status != "ACTIVE":
        checks.append(error("PO_STATUS", f"PO status is {status or 'missing'}, not ACTIVE."))
    if not po.lines:
        checks.append(error("NO_LINES", "No packs found.", "lines"))
    if not po.po_date or not po.ship_date:
        checks.append(error("NO_DATES", "Order date or ship date not found.", "ship_date"))
    for fc, net in sorted(first_costs):
        if _n(fc) != _n(net):
            checks.append(
                warning(
                    "NET_FIRST_COST",
                    f"Price {float(net):g} is the net first cost, as in the PO total "
                    f"(first cost {float(fc):g} before the defective allowance).",
                    "lines",
                )
            )
    if canada:
        checks.append(
            warning(
                "CANADA_PRICE",
                "Wal-Mart Canada: the order is in USD (the PO also has CND). Net first cost was agreed "
                "for Wal-Mart USA; check that it is right here too.",
                "lines",
            )
        )
    if po.lines and (not names or (canada and len(names) < len(full))):
        where = "pack descriptions" if canada else "comments"
        checks.append(
            warning("COLOR_NAMES", f"Colour names not found in the {where}: check the colours.", "lines")
        )
    said = set(re.findall(r"^(?:.*\s)?STYLE\s+([A-Z]+\d\w*)\s*$", body, re.M))
    used = {line.style for line in po.lines}
    if said and used and not said & used:
        checks.append(
            warning(
                "STYLE_MISMATCH",
                f"The comments say style {', '.join(sorted(said))} but the items are "
                f"{', '.join(sorted(used))}: check with the buyer.",
                "lines",
            )
        )
    return po
