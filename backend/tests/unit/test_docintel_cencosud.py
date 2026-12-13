"""The Cencosud proforma invoice reader on made-up workbooks (the cases of the Hub's
``test_po_readers.py``), read through intake's own spreadsheet reader."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from fortunex.docintel import Grid, SourceDocument, read, recognise
from fortunex.docintel.evidence import Evidence
from fortunex.docintel.model import BuyerOrder, Severity
from fortunex.platform.documents.domain.rules import FileKind
from fortunex.platform.documents.reading.readers import read_file

HEAD = ["", "N°", "Style No", "Brand", "Color", "Size Breakdown", "Size", "Size 1", "Size 2", "Size 3",
        "Order Quantity", "UNIT FOB PRICE (DOLAR)", "TOTAL FOB amount (DOLAR)"]  # fmt: skip


def source(path: Path) -> SourceDocument:
    result = read_file(path, FileKind.XLSX)
    sheets = tuple(Grid(s.name, s.rows) for s in result.sheets)
    return SourceDocument(name=path.name, kind="XLSX", sheets=sheets, path=path)


def top(no: str, *, shipment: str = "FOB") -> list[list[Any]]:
    return [
        ["", "PROFORMA INVOICE"],
        ["", "PROFORMA INVOICE #:", "", no],
        ["", "PROFORMA DATE:", "", "07-01-2027"],
        ["", "SHIPMENT TERM:", shipment, "LAST SHIPPING DATE:", "03-04-2027"],
        ["", "Name:", "", "CENCOSUD EXAMPLE S.A."],
        ["", "Address:", "", "SANTIAGO, CHILE."],
    ]


def save(path: Path, summary: list[Any], rows: list[list[Any]]) -> BuyerOrder:
    wb = Workbook()
    resumen: Any = wb.active
    resumen.title = "RESUMEN"
    resumen.append(["Nombre PI", "Total FOB", "Total QTY's"])
    resumen.append(summary)
    sheet = wb.create_sheet(summary[0])
    for row in rows:
        sheet.append(row)
    wb.save(path)
    document = source(path)
    found = recognise(document)
    assert found is not None
    assert (found.reader, found.needs_file, found.doc_type) == ("cencosud_pi", True, "BUYER_PO")
    (order,) = read(document, found.reader).records
    return order


def pi(
    path: Path,
    sizes: str = "34-36",
    price: Any = "USD 7,20",
    q1: Any = 10,
    q2: Any = 20,
    qty: Any = 30,
    amount: Any = 216,
    total: Any = 30,
    color: str = "Negro",
    summary_qty: int = 30,
    shipment: str = "FOB",
) -> BuyerOrder:
    rows = [
        *top("PI27X", shipment=shipment),
        HEAD,
        ["", 1, "601X", "EX", color, "1-2", sizes, q1, q2, 0, qty, price, amount],
        ["", "", "", "", "", "", "", 10, 20, 0, total, "", amount],
        ["", "PAYMENT TERM:", "", "45 DAYS"],
    ]
    return save(path, ["PI27X", amount, summary_qty], rows)


def unsaved(path: Path, last: int = 9, cartons: tuple[int, int] = (1, 2)) -> BuyerOrder:
    """A PI straight from Cencosud's system: the totals are formulas with no saved result."""
    rows = [
        *top("PI28X"),
        [*HEAD, "QTY pcs. per INNER PACK", "QTY pcs. per MASTER CARTON", "TOTAL QTY of MASTER CARTONS"],
        ["", 1, "601X", "EX", "Azul", "1-2", "4-6", 8, 16, 0, 24, "USD 5,75", 138, 12, "2", cartons[0]],
        ["", 2, "601X", "EX", "Negro", "1-2", "4-6", 16, 32, 0, 48, "USD 5,75", 276, 12, "2", cartons[1]],
        [*[""] * 10, f"=+SUM(K8:K{last})", "", f"=+SUM(M8:M{last})"],
        ["", "PAYMENT TERM:", "", "45 DAYS"],
    ]
    return save(path, ["PI28X", "=PI28X!M10", "=PI28X!K10"], rows)


def errors(order: BuyerOrder) -> set[str]:
    return {c.code for c in order.checks if c.severity is Severity.ERROR}


def codes(order: BuyerOrder) -> set[str]:
    return {c.code for c in order.checks}


def test_sizes_in_one_cell_and_decimal_comma(tmp_path):
    order = pi(tmp_path / "pi.xlsx")
    assert errors(order) == set()
    assert (order.po_number, order.buyer_name, order.brand) == ("PI27X", "CENCOSUD EXAMPLE S.A.", "EX")
    assert (order.po_date, order.ship_date) == (date(2027, 1, 7), date(2027, 4, 3))
    assert (order.currency, order.delivery_term, order.payment_terms) == ("USD", "FOB", "45 DAYS")
    assert order.country == "CL"
    (line,) = order.lines
    assert (line.style, line.color_name, line.unit_price) == ("601X", "Negro", 7.2)
    assert line.sizes == {"34": 10, "36": 20}
    assert (order.total_quantity, order.total_amount) == (30, 216.0)
    assert (order.printed_total_quantity, order.printed_total_amount) == (30, 216.0)
    assert "PI_AS_PO" in codes(order)  # a person always checks: the file has no PO number


def test_a_text_number_is_not_mixed_up_with_a_number_cell(tmp_path):
    # text "1.128" is 1,128 pieces; the number cell 7.125 is seven and an eighth
    order = pi(
        tmp_path / "pi.xlsx",
        price=7.125,
        q1="1.128",
        q2=2,
        qty="1.130",
        amount=8051.25,
        total=1130,
        summary_qty=1130,
    )
    assert errors(order) == set()
    assert (order.total_quantity, order.lines[0].unit_price) == (1130, 7.125)


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        ({"sizes": "34"}, "LINE_SIZES"),  # two quantities for one size
        ({"sizes": "34-34"}, "LINE_SIZES"),
        ({"q2": 21}, "LINE_SIZES"),
        ({"price": "USD 7,30"}, "LINE_AMOUNT"),
        ({"total": 31}, "PO_TOTAL"),
        ({"color": ""}, "LINE_INCOMPLETE"),
        ({"summary_qty": 29}, "SUMMARY_TOTAL"),
        ({"total": ""}, "NO_TOTALS"),
        ({"shipment": ""}, "HEADER_MISSING"),  # never the label that follows it
    ],
)
def test_any_difference_is_an_error(tmp_path, changed, code):
    assert code in errors(pi(tmp_path / "pi.xlsx", **changed))


def test_totals_without_a_saved_result_need_the_right_sum_and_cartons(tmp_path):
    order = unsaved(tmp_path / "a.xlsx")
    assert errors(order) == set()
    assert (order.total_quantity, order.total_amount) == (72, 414.0)
    assert order.printed_total_amount is None  # nothing was printed: the reviewer is told
    assert "UNSAVED_TOTALS" in codes(order)
    assert "NO_TOTALS" in errors(unsaved(tmp_path / "b.xlsx", last=8))  # a line outside the sum
    assert "NO_TOTALS" in errors(unsaved(tmp_path / "c.xlsx", cartons=(1, 3)))


def test_the_review_screen_can_point_at_day_first_dates_and_decimal_commas(tmp_path):
    pi(tmp_path / "pi.xlsx")
    evidence = Evidence(source(tmp_path / "pi.xlsx"))
    for value in ("2027-04-03", 7.2):
        assert evidence.locate(value) is not None, value


def test_other_workbooks_are_not_taken(tmp_path):
    wb = Workbook()
    sheet: Any = wb.active
    sheet.append(["CENCOSUD", "COMMERCIAL INVOICE"])
    wb.save(tmp_path / "x.xlsx")
    assert recognise(source(tmp_path / "x.xlsx")) is None


def test_without_the_file_it_is_an_error_not_a_crash(tmp_path):
    pi(tmp_path / "pi.xlsx")
    document = source(tmp_path / "pi.xlsx")
    out = read(SourceDocument(document.name, "XLSX", sheets=document.sheets), "cencosud_pi")
    assert out.records == []
    assert {c.code for c in out.checks} == {"READER_FAILED"}
