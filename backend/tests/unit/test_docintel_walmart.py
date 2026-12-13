"""The Wal-Mart import PO reader on made-up orders (the cases of the Hub's ``test_walmart_po.py``):
pieces = cartons x pieces per carton, always checked against the PO's own totals."""

from __future__ import annotations

from datetime import date

import pytest

from fortunex.docintel import SourceDocument, read, recognise
from fortunex.docintel.model import BuyerOrder, Severity
from fortunex.docintel.readers.walmart_po import CANADA, USA, color_names
from fortunex.platform.documents.domain.rules import FileKind
from fortunex.platform.documents.reading.readers import read_file

NO = "0100000001"
COMMENT = (
    "STYLE ZZ100SP27\nTOTAL QUANTITY : 99999/PCS\n"
    "COLOR : POWER RED_ CREAM 100 HEART - 60000/PCS & DARKEST NAVY_CREAM 100 HEART - 39999/PCS\n"
)
ASSORTMENT = "Single Product Assortment , Type: Different Item"


def head(no: str, page: int) -> str:
    return (
        f"Purchase Order: {no} WAL-MART INC. USA Page: {page}\n"
        "Status: ACTIVE Print Date: 09/02/2026 04:33:19 By: X\n"
        "Quote Id: 1 /\\/\\ IMPORT PURCHASE ORDER /\\/\\ Create Date: 08/31/2026\n"
    )


def pack(page: int, cartons: str, each: int, rows: list[tuple], kind: str = ASSORTMENT, no: str = NO) -> str:
    items = "".join(
        f"{c} {s} {q} 688758986 8941102612284\nZZ100SP27 FA CREW DEL WK 50 2026\n" for c, s, q in rows
    )
    return (
        "Pack Description: CREW SUBCLASS/FINELINE: 00/1 Pack #: 1 USD\n"
        "Product Desc1: CREW FIRST COST 10.5000\n"
        f"NET FIRST COST 10.3950\nQty (ea): {each} {each} Each Wgt:\nTotal Cartons per Line: {cartons}\n"
        # the pack's table is printed on the next page
        f"{head(no, page)}Vendor Stock: ZZ100SP27\nAssortment Ind: {kind}\n{items}{COMMENT}"
    )


def usa(
    no: str = NO,
    cartons: str = "1,005",
    pcs: str = "6,040",
    amount: str = "62,785.80",
    packs: str = "",
    status: str = "ACTIVE",
) -> str:
    packs = packs or (
        pack(2, "5", 8, [("DANCRE", "XXL", 4), ("DANCRE", "XS", 4)], no=no)
        + pack(3, "1,000", 6, [("PORECA", "S", 2), ("PORECA", "M", 4)], no=no)
    )
    return (
        f"{head(no, 1).replace('Status: ACTIVE', f'Status: {status}')}"
        f"EASTVALE-FLOW 10/05/2026 {cartons} {pcs} 18.6680 2387.00 {amount} 86,160.00 USD\n"
        f"10/12/2026 659.2(feet)\n"
        "Whse Cancel Date: 12/14/2026 Consolidator: X Incoterm: FOB\nLoading Port: CTG Season: 0127\n"
        f"Purchase Order: {no} Payment Method: Open Account - Cargo Receipt Business Format: WALMART/SC\n"
        f"Container Size: 40' Net Days Due: 90\n{COMMENT}{packs}"
    )


def canada(
    usd: str = "78.00",
    cnd: str = "109.20",
    pcs: str = "26",
    price: str = "3.0000 4.2000",
    items: list[tuple] | None = None,
    desc: str = "GR TOP- HIGH RISK RED",
    company: str = CANADA,
    bid: str = "USD",
    currencies: str = "USD CND",
) -> str:
    """One pack of 13 pieces in 2 cartons, at USD 3.00 and 1.4 CND for a dollar."""
    top = (
        f"Purchase Order: 5700000001 {company} Page: 1\n"
        f"Status: ACTIVE Print Date: 10/15/2026 00:22:40 By: X\n"
        "Quote Id: 1 /\\/\\ IMPORT PURCHASE ORDER /\\/\\ Create Date: 10/14/2026\n"
        f"Negotiation Date: 10/01/2026 Exchange Rate: 1.40000 Bid Currency: {bid} Revised Date: 10/14/2026\n"
    )
    red = "RED-HIGH RISK R"
    rows = items or [(red, "L/G", 5), (red, "S/P", 3), (red, "XS", 1), (red, "M/M", 4)]
    lines = "".join(f"{c} {s} {q} 051270756 0000024869781 8941102622283\nZZ1 GR TOP\n" for c, s, q in rows)
    return (
        f"{top}VANCOUVER, CANADA 01/22/2027 2 {pcs} 0.7059 42.90 {cnd} 130.00 200.00 70.00CND\n"
        f"01/29/2027 24.9286(feet) {usd} 92.86 142.86 -50.00USD\n"
        "Whse Cancel Date: 04/04/2027 Consolidator: X Incoterm: FOB\nLoading Port: CTG Season: 227\n"
        "Purchase Order: 5700000001 Payment Method: Open Account - Cargo Receipt "
        "Business Format: WALMART/SC\n"
        "Container Size: 40' Net Days Due: 90\nTOTAL QUANTTITY: 99999 PCS\n"
        f"Pack Description: {desc} SUBCLASS/FINELINE: 00/1 Pack #: 1 {currencies}\n"
        "Product Desc1: GR TOP FIRST COST 3.1000 4.3400\n"
        f"NET FIRST COST {price}\nQty (ea): 13 13 Each Wgt: STORE COST 1.0 1.4\n"
        f"{top.replace('Page: 1', 'Page: 2')}"
        f"Total Cartons per Line: 2\nVendor Stock: ZZ1\nAssortment Ind: {ASSORTMENT}\n{lines}"
    )


def source(text: str, name: str = "order.rtf") -> SourceDocument:
    return SourceDocument(name=name, kind="RTF", pages=(text,))


def orders(text: str, name: str = "order.rtf") -> list[BuyerOrder]:
    return read(source(text, name), "walmart_po").records


def one(text: str, name: str = "order.rtf") -> BuyerOrder:
    (order,) = orders(text, name)
    return order


def errors(order: BuyerOrder) -> set[str]:
    return {c.code for c in order.checks if c.severity is Severity.ERROR}


def codes(order: BuyerOrder) -> set[str]:
    return {c.code for c in order.checks}


def test_recognised_without_a_type_and_not_confused_with_other_text():
    found = recognise(source(usa()))
    assert found is not None
    assert (found.reader, found.needs_file) == ("walmart_po", False)
    assert recognise(source("Hello")) is None


def test_usa_pieces_are_cartons_times_pack():
    order = one(usa())
    assert errors(order) == set()
    assert (order.po_number, order.buyer_name) == (NO, USA)
    assert (order.total_quantity, round(order.total_amount, 2)) == (6040, 62785.80)
    assert [(ln.color_name, ln.sizes) for ln in order.lines] == [
        ("DARKEST NAVY_CREAM 100 HEART", {"XS": 20, "XXL": 20}),
        ("POWER RED_ CREAM 100 HEART", {"S": 2000, "M": 4000}),
    ]
    assert (order.po_date, order.ship_date) == (date(2026, 8, 31), date(2026, 10, 5))
    assert (order.delivery_term, order.payment_terms) == ("FOB", "Open Account - Cargo Receipt, 90 days")
    assert "NET_FIRST_COST" in codes(order)  # the price is net of the allowance: the reviewer is told


def test_single_item_pack_multiplies_up_to_the_carton():
    packs = pack(2, "13", 12, [("PORECA", "XS", 1)], kind="Single Item Pack")
    order = one(usa(cartons="13", pcs="156", amount="1,621.62", packs=packs))
    assert (errors(order), order.total_quantity) == (set(), 156)


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        ({"pcs": "6,041"}, "QTY_TOTAL"),
        ({"cartons": "1,006"}, "CARTON_TOTAL"),
        ({"amount": "62,790.00"}, "AMOUNT_TOTAL"),
        ({"status": "CANCELLED"}, "PO_STATUS"),
        ({"packs": pack(2, "5", 8, [("DANCRE", "XS", 4)])}, "PACK_SIZES"),
    ],
)
def test_usa_any_difference_from_the_po_is_an_error(changed, code):
    assert code in errors(one(usa(**changed)))


def test_two_orders_in_one_file_stay_apart():
    found = orders(usa("0100000001") + usa("0100000002"))
    assert [(o.po_number, o.total_quantity, errors(o)) for o in found] == [
        ("0100000001", 6040, set()),
        ("0100000002", 6040, set()),
    ]


def test_unclear_colour_keeps_the_code_and_says_so():
    assert color_names(["RED"], "COLOR : DARK RED - 5/PCS & POWER RED - 5/PCS") == {}
    order = one(usa().replace("COLOR :", "SHADE :"))
    assert {ln.color_name for ln in order.lines} == {"DANCRE", "PORECA"}
    assert "COLOR_NAMES" in codes(order)


def test_another_style_in_the_comments_is_pointed_out():
    assert "STYLE_MISMATCH" not in codes(one(usa()))
    assert "STYLE_MISMATCH" in codes(one(usa().replace("STYLE ZZ100SP27", "STYLE ZZ200SP27")))


@pytest.mark.parametrize(
    ("name", "odd"),
    [
        ("0100000001_1440.rtf", False),
        ("21873579_0100000001.rtf", False),
        ("order.rtf", False),
        ("0100000009_1440.rtf", True),
    ],
)
def test_file_named_after_another_po_is_pointed_out(name, odd):
    assert ("FILE_NAME_PO" in codes(one(usa(), name))) is odd


def test_canada_is_a_usd_order_with_full_colour_and_canadian_sizes():
    order = one(canada())
    assert errors(order) == set()
    assert (order.total_quantity, order.total_amount, order.currency) == (26, 78.0, "USD")
    assert (order.bill_to, order.country, order.destination) == (CANADA, "CA", "VANCOUVER, CANADA")
    assert order.ship_date == date(2027, 1, 22)
    (line,) = order.lines
    assert (line.style, line.color_code, line.color_name) == ("ZZ1", "RED-HIGH RISK R", "HIGH RISK RED")
    assert list(line.sizes.items()) == [("XS", 2), ("S/P", 6), ("M/M", 8), ("L/G", 10)]
    assert "CANADA_PRICE" in codes(order)  # a person always checks a Canada price


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        ({"usd": "78.10"}, "AMOUNT_TOTAL"),
        ({"cnd": "109.30"}, "CND_TOTAL"),
        ({"pcs": "27"}, "QTY_TOTAL"),
        ({"price": "4.2000 3.0000"}, "PACK_RATE"),
        ({"price": "3.0000"}, "PACK_RATE"),
        ({"currencies": "CND USD"}, "PACK_RATE"),
        ({"bid": "CND"}, "NO_BID_CURRENCY"),
        ({"items": [("RED", "BIG P", 13)]}, "UNKNOWN_SIZE"),
        ({"items": [("RED", "XS", 12)]}, "PACK_SIZES"),
    ],
)
def test_canada_any_doubt_is_an_error(changed, code):
    assert code in errors(one(canada(**changed)))


@pytest.mark.parametrize("desc", ["GR TOP- ZINFANDEL", "OTHER NAME- HIGH RISK RED", "GR TOP"])
def test_canada_colour_that_does_not_match_the_item_keeps_its_code(desc):
    order = one(canada(desc=desc))
    assert (errors(order), order.lines[0].color_name) == (set(), "RED-HIGH RISK R")
    assert "COLOR_NAMES" in codes(order)


@pytest.mark.parametrize(
    "text", [canada(company="WAL-MART DE MEXICO"), usa().replace("WAL-MART INC. USA", "WAL-MART CHILE")]
)
def test_another_walmart_company_is_never_taken_as_usa_or_canada(text):
    order = one(text)
    assert "UNSUPPORTED_COMPANY" in errors(order)
    assert order.bill_to not in (USA, CANADA)


@pytest.mark.parametrize(("text", "pieces"), [(usa(), 6040), (canada(), 26)])
def test_an_rtf_file_reads_the_same_through_intake(tmp_path, text, pieces):
    body = text.replace("\\", "\\\\").replace("\n", "\\par\n")
    path = tmp_path / "order.rtf"
    path.write_text("{\\rtf1\\ansi " + body + "}", encoding="latin-1")
    result = read_file(path, FileKind.RTF)
    document = SourceDocument(name=path.name, kind="RTF", pages=tuple(p.text for p in result.pages))
    found = recognise(document)
    assert found is not None
    assert found.reader == "walmart_po"
    (order,) = read(document, found.reader).records
    assert (errors(order), order.total_quantity) == (set(), pieces)
