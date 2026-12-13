"""The two Falabella PDF readers (proforma invoice and vendor-portal PO) on made-up page texts. The
real files are compared with the Hub in ``test_docintel_samples.py``."""

from __future__ import annotations

from datetime import date

import pytest

from fortunex.docintel import SourceDocument, read, recognise
from fortunex.docintel.model import BuyerOrder, Severity

PI = """Vendor: Example Limited
Vendor Tel : 1 Vendor Fax : Issue Date : 2027-01-12
Buying Agent : Falabella Trading Spa Delivery Date : 2027-04-06
Customer: FALABELLA EXAMPLE S.A.
PROFORMA INVOICE PI No : ZZ27CO000001FOT-2 Import REF No : 1COFA/27J05
Brand : MY BRAND Country of Destination : Colombia Country Of Origin : Bangladesh Place of Issue : X
Sale Term : FOB Chittagong/Bangladesh Currency : USD Stuffing Code : ID2
Style No. Final Brand Spanish Description Type Composition Color Code DC QTY UOM
74%Ctn 25%Poly APPLICA DARK 1716.01716.00
ZZ ONE W27 MYBRAND 2027-04-06 JEANS Woven 1%Spandex BLE BLUE@34/24/4 Not Applicable No Squ(1) B 8030 5.75 10 PCS 57.50 22 1
DARK
BLUE@36/26/6 5.75 20 PCS 115.00
MEDIO@34/24/4 5.75 30 PCS 172.50
Subttl:ZZ ONE W27 60 PCS 345.00 0 1716.00
ZZTWO MYBRAND 2027-04-06 JEANS Woven 100%Cotton BLE BLACK@34/24/4 Not Applicable No Squ(1) B 8030 1,000.00 2 PCS 2,000.00
Subttl:ZZTWO 2 PCS 2,000.00 0 1716.00
Total : 62 2,345.00 0.00 1716.00
Additional Charge :
Total : 2,345.00 0.00
Ship Mode : SEA Forwarder : X
Payment Term To Vendor : TT 15 after Shipment
"""  # noqa: E501 - rows as the PDF prints them

PO_HEAD = """Purchase Order
Ship To Country: Chile Customer Name: Falabella Example Order No.: ZZ27CL000001FOT
Vendor Name: Example Agent Name: FALABELLA TRADING Merchandiser Name: X
Agent Hierarchy: Men Payment Terms: TT Buyer Name: X
"""
COLUMNS = "Line NoColor FOB Price(USD) Quantity Total Amount Retail Price UPC/EAN Delivery Date"


def block(quantity: str, amount: str, *rows: str) -> str:
    return (
        f"{PO_HEAD}Style No.: ZZ ONE W27 Sleeve Type: Not Applicable Agent Season Code: X\n"
        "Final Brand: MY BRAND Product Season Code: X Customer Season Code:Summer2027\n"
        f"Total Amount: {amount} Total Quantity: {quantity}\n{COLUMNS}\n" + "\n".join(rows)
    )


def more(*rows: str) -> str:
    return f"{PO_HEAD}{COLUMNS}\n" + "\n".join(rows)


def row(n: int, color: str, size: str, qty: int, day: str = "22/06/2027", price: float = 8.5) -> str:
    return f"{n} {color}@{size} {price} {qty} {qty * price:,.2f} 34,990.00 2990000000000 {day}"


def pdf(*pages: str) -> SourceDocument:
    return SourceDocument(name="order.pdf", kind="PDF", pages=pages)


def orders(*pages: str) -> list[BuyerOrder]:
    document = pdf(*pages)
    found = recognise(document)
    assert found is not None
    assert found.needs_file is False
    return read(document, found.reader).records


def errors(order: BuyerOrder) -> set[str]:
    return {c.code for c in order.checks if c.severity is Severity.ERROR}


def codes(order: BuyerOrder) -> set[str]:
    return {c.code for c in order.checks}


# --- proforma invoice --------------------------------------------------------------------------------
def test_pi_header_styles_and_wrapped_colours():
    (order,) = orders(PI, "Compliance Declaration\nTotal : 1 1.00")
    assert order.checks == []
    assert (order.po_number, order.buyer_name) == ("ZZ27CO000001FOT-2", "FALABELLA EXAMPLE S.A.")
    assert (order.po_date, order.ship_date) == (date(2027, 1, 12), date(2027, 4, 6))
    assert (order.brand, order.country, order.currency) == ("MY BRAND", "CO", "USD")
    assert (order.delivery_term, order.payment_terms, order.ship_mode) == (
        "FOB",
        "TT 15 after Shipment",
        "SEA",
    )
    assert [(ln.style, ln.color_name, ln.sizes, ln.amount) for ln in order.lines] == [
        ("ZZ ONE W27", "DARK BLUE", {"34/24/4": 10, "36/26/6": 20}, 172.5),  # the whole style name
        ("ZZ ONE W27", "MEDIO", {"34/24/4": 30}, 172.5),
        ("ZZTWO", "BLACK", {"34/24/4": 2}, 2000.0),
    ]
    assert (order.printed_total_quantity, order.printed_total_amount) == (62, 2345.0)


def test_pi_neighbouring_column_is_not_part_of_the_colour():
    """Two "Not Applicable" cells wrap beside the first row and print as one word, "APPLICAAPPLICA":
    the colour is BLACK, not "APPLICAAPPLICA BLACK" (Falabella PI MV27CL989689FOT-4)."""
    first = "ZZTWO MYBRAND 2027-04-06 JEANS Woven 100%Cotton BLE BLACK@34/24/4"
    text = PI.replace(first, f"NOT NOT\nMEN'S BOTTOM APPLICAAPPLICA\n{first}")
    text = text.replace("1,000.00 2 PCS 2,000.00", "1,000.00 1 PCS 1,000.00")
    text = text.replace("Subttl:ZZTWO", "BLACK@36/26/6 1,000.00 1 PCS 1,000.00\nSubttl:ZZTWO")
    (order,) = orders(text)
    assert order.checks == []
    assert [(ln.color_name, ln.sizes) for ln in order.lines if ln.style == "ZZTWO"] == [
        ("BLACK", {"34/24/4": 1, "36/26/6": 1})
    ]


def test_pi_wrapped_colour_seen_once_must_be_checked():
    """Nothing confirms a colour start taken from a line of mixed columns when no other row repeats it."""
    text = PI.replace("DARK\nBLUE@36/26/6 5.75 20 PCS 115.00\n", "")
    text = text.replace("W27 60 PCS 345.00", "W27 40 PCS 230.00").replace(
        "Total : 62 2,345.00", "Total : 42 2,230.00"
    )
    (order,) = orders(text)
    assert errors(order) == set()
    assert codes(order) == {"COLOUR_UNCONFIRMED"}
    assert order.lines[0].color_name == "DARK BLUE"


def test_pi_sizes_at_another_price_become_their_own_line():
    text = PI.replace("BLUE@36/26/6 5.75 20 PCS 115.00", "BLUE@36/26/6 5.00 23 PCS 115.00")
    text = text.replace("W27 60 PCS", "W27 63 PCS").replace("Total : 62", "Total : 65")
    (order,) = orders(text)
    assert errors(order) == set()
    assert [(ln.color_name, ln.unit_price) for ln in order.lines[:2]] == [
        ("DARK BLUE", 5.75),
        ("DARK BLUE", 5.0),
    ]


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [
        ("Total : 62 ", "Total : 63 ", "PO_TOTAL"),
        ("2,345.00 0.00 1716.00", "2,346.00 0.00 1716.00", "PO_TOTAL"),
        ("W27 60 PCS", "W27 61 PCS", "STYLE_TOTAL"),
        ("MEDIO@34/24/4 5.75 30 PCS 172.50\n", "", "STYLE_TOTAL"),
        ("Subttl:ZZTWO 2 PCS 2,000.00 0 1716.00\n", "", "NO_SUBTOTAL"),
    ],
)
def test_pi_that_contradicts_itself_is_an_error(old, new, code):
    assert old in PI
    (order,) = orders(PI.replace(old, new))
    assert code in errors(order)


def test_pi_without_a_total_is_an_error():
    (order,) = orders(PI.replace("Total : ", "Sum : "))
    assert "NO_TOTALS" in errors(order)


# --- vendor-portal PO --------------------------------------------------------------------------------
def test_po_block_goes_on_over_the_next_page():
    (order,) = orders(
        block("60", "510.00", row(1, "MED BLUE", "44/34", 20), "Inner Qty: 14", row(2, "RAW", "40/30", 10)),
        more(row(3, "MED BLUE", "40/30", 25), row(4, "BLACK", "40/30", 5, day="20/06/2027")),
    )
    assert errors(order) == set()
    assert (order.po_number, order.buyer_name, order.country) == (
        "ZZ27CL000001FOT",
        "Falabella Example",
        "CL",
    )
    assert (order.currency, order.delivery_term, order.season) == ("USD", "FOB", "Summer2027")
    assert (order.payment_terms, order.brand) == ("TT", "MY BRAND")
    assert [(ln.style, ln.color_name, list(ln.sizes.items())) for ln in order.lines] == [
        ("ZZ ONE W27", "MED BLUE", [("40/30", 25), ("44/34", 20)]),  # sizes in order
        ("ZZ ONE W27", "RAW", [("40/30", 10)]),
        ("ZZ ONE W27", "BLACK", [("40/30", 5)]),
    ]
    assert order.ship_date == date(2027, 6, 20)  # the earliest
    assert order.po_date is None  # the print has none: never made up
    assert {"SEVERAL_DATES", "PI_IS_THE_ORDER"} <= codes(order)


def test_po_deliveries_stay_apart():
    first, second = orders(
        block("20", "170.00", row(1, "RAW", "40/30", 20)),
        block("30", "255.00", row(1, "RAW", "40/30", 30)),
    )
    assert [(o.po_number, o.total_quantity, errors(o)) for o in (first, second)] == [
        ("ZZ27CL000001FOT/1", 20, set()),
        ("ZZ27CL000001FOT/2", 30, set()),
    ]
    assert "DELIVERY_NUMBER" in codes(first)


def test_po_that_does_not_add_up_is_an_error():
    (order,) = orders(block("21", "171.00", row(1, "RAW", "40/30", 20)))
    assert {"QTY_TOTAL", "AMOUNT_TOTAL"} <= errors(order)
    (order,) = orders(more(row(1, "RAW", "40/30", 20)))
    assert "NO_TOTALS" in errors(order)


def test_other_documents_are_not_taken():
    assert recognise(pdf("PROFORMA INVOICE of another buyer")) is None
    assert recognise(pdf("Purchase Order\nOrder No.: 1 of another buyer")) is None
