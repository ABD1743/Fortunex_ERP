"""Rule-based document classification (guide §1.2): one case per document type, plus the
look-alikes each rule must not confuse, references and duplicate keys."""

from __future__ import annotations

import pytest

from fortunex.platform.documents.domain.classification import (
    AUTO_THRESHOLD,
    DocType,
    DocumentText,
    Sheet,
    classify,
    container_check_digit_ok,
    duplicate_keys,
    find_references,
)
from fortunex.platform.documents.domain.rules import FileKind


def pdf(*pages: str, name: str = "file.pdf") -> DocumentText:
    return DocumentText(name, FileKind.PDF, pages=list(pages))


def sheet(*rows: list[str], name: str = "file.xlsx") -> DocumentText:
    return DocumentText(name, FileKind.XLSX, sheets=[Sheet("Sheet1", [list(r) for r in rows])])


BUYER_PO = pdf(
    "PURCHASE ORDER\nPO NO: 4501234567\nOrder date: 01/03/2026\nShip date: 15/05/2026\n"
    "Style No: FX-1001  Colour: NAVY  Size S M L XL\nQuantity 12,000 pcs  Unit price USD 4.25 FOB\n"
    "Delivery terms: FOB Chittagong  Payment terms: L/C at sight"
)
SALES_ORDER = sheet(
    ["Buyer PO", "Style", "Colour", "Size", "Qty", "FOB Price", "Ship Date"],
    ["4501234567", "FX-1001", "NAVY", "M", "1200", "4.25", "2026-05-15"],
)
COST_SHEET = sheet(
    ["COST BREAKDOWN"], ["Fabric", "1.20", "yd"], ["Trims", "0.35"], ["CM", "1.10"], ["FOB", "4.25"]
)
TECH_PACK = pdf(
    "STYLE #: FX-1001  SEASON: SS27  CUSTOMER: Example Buyer\nFABRIC: 100% cotton jersey 160 GSM\n"
    "COLORWAY: NAVY / WHITE\nPOINT OF MEASURE  S  M  L\nChest 1/2  50 52 54\nGRADING +2",
    name="FX-1001 techpack.pdf",
)
PACKING = pdf(
    "VENDOR PACKING INSTRUCTION\nPACKING DETAILS\nRatio pack 1-2-2-1 per carton, 24 pcs\nCarton marks …"
)
FACTORY_INVOICE = pdf(
    "COMMERCIAL INVOICE\nSHIPPER / MANUFACTURER: Example Garments Ltd, Gazipur, Bangladesh\n"
    "FOR ACCOUNT AND RISK OF: FORTUNEX LIMITED, Hong Kong\nINVOICE NO: EGL/2026/118\nPO NO: 4501234567"
)
OWN_INVOICE = pdf(
    "COMMERCIAL INVOICE\nSHIPPER: FORTUNEX LIMITED, Hong Kong\n"
    "CONSIGNEE: Example Buyer Inc.\nINVOICE NO: FL-2026-0042"
)
SHIPMENT_ADVICE = sheet(
    ["Container No", "Seal No", "Invoice No", "Cartons"],
    ["MSCU1234566", "SL-99812", "EGL/2026/118", "620"],
)
BILL_OF_LADING = pdf(
    "BILL OF LADING\nB/L NO: MEDUXY123456\nSHIPPER: Example Garments Ltd\nPort of loading: Chittagong"
)


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        (BUYER_PO, DocType.BUYER_PO),
        (SALES_ORDER, DocType.SALES_ORDER_EXCEL),
        (COST_SHEET, DocType.COST_SHEET),
        (TECH_PACK, DocType.TECH_PACK),
        (PACKING, DocType.PACKING_INSTRUCTION),
        (FACTORY_INVOICE, DocType.FACTORY_INVOICE),
        (OWN_INVOICE, DocType.COMMERCIAL_DOCUMENT),
        (SHIPMENT_ADVICE, DocType.SHIPMENT_ADVICE),
        (BILL_OF_LADING, DocType.COMMERCIAL_DOCUMENT),
    ],
    ids=lambda v: v.value if isinstance(v, DocType) else "",
)
def test_each_document_type_is_recognised(doc: DocumentText, expected: DocType) -> None:
    result = classify(doc)
    assert result.doc_type == expected, result.as_json()
    assert result.confidence >= AUTO_THRESHOLD
    assert not result.needs_review


def test_known_buyer_layout_wins_with_high_confidence() -> None:
    result = classify(pdf("SPARC GROUP LLC PURCHASE ORDER AS OF 03/01/2026\nINFOR NEXUS\nPO 12345"))
    assert result.doc_type == DocType.BUYER_PO
    assert result.confidence >= 0.95
    assert result.detail == "SPARC Group (Infor Nexus)"


def test_unclear_document_goes_to_review() -> None:
    result = classify(pdf("Minutes of the weekly production meeting. Nothing to order today."))
    assert result.doc_type is None
    assert result.needs_review
    assert result.as_json()["doc_type"] is None


def test_upc_label_list_is_not_a_sales_order() -> None:
    labels = sheet(["Style", "Colour", "Size", "Qty", "UPC"], ["FX-1001", "NAVY", "M", "10", "012345678905"])
    assert classify(labels).doc_type != DocType.SALES_ORDER_EXCEL


def test_invoice_grid_is_not_a_sales_order() -> None:
    invoice = sheet(
        ["COMMERCIAL INVOICE"],
        ["Buyer PO", "Style", "Colour", "Size", "Qty", "FOB Price"],
        ["4501234567", "FX-1001", "NAVY", "M", "1200", "4.25"],
    )
    assert classify(invoice).doc_type != DocType.SALES_ORDER_EXCEL


def test_packing_list_is_commercial_not_packing_instruction() -> None:
    result = classify(pdf("PACKING LIST NO: PL-118\nCartons 620  Net weight 3,100 kg"))
    assert result.doc_type == DocType.COMMERCIAL_DOCUMENT
    assert result.detail == "Packing list"


def test_dates_are_not_references() -> None:
    assert find_references(pdf("PO NO: 15/05/2026")) == ()


def test_references_are_found_and_normalised() -> None:
    refs = find_references(FACTORY_INVOICE)
    assert "PO:4501234567" in refs
    assert "INVOICE:EGL/2026/118" in refs
    assert any(r.startswith("CONTAINER:") for r in find_references(SHIPMENT_ADVICE))


def test_order_grid_columns_give_references() -> None:
    refs = find_references(SALES_ORDER)
    assert "PO:4501234567" in refs
    assert "STYLE:FX-1001" in refs


@pytest.mark.parametrize(
    ("owner", "serial", "digit", "ok"),
    [("MSCU", "123456", "6", True), ("MSCU", "123456", "5", False), ("CSQU", "305438", "3", True)],
)
def test_container_check_digit(owner: str, serial: str, digit: str, ok: bool) -> None:
    assert container_check_digit_ok(owner, serial, digit) is ok


def test_container_with_wrong_check_digit_is_not_a_reference() -> None:
    doc = sheet(["Container No", "Seal No"], ["MSCU1234565", "SL-1"])
    assert not any(r.startswith("CONTAINER:") for r in find_references(doc))


def test_duplicate_keys_follow_the_document_family() -> None:
    refs = ["PO:4501234567", "INVOICE:EGL/2026/118", "STYLE:FX-1001"]
    assert duplicate_keys(DocType.BUYER_PO, refs) == ["PO:4501234567"]
    assert duplicate_keys(DocType.FACTORY_INVOICE, refs) == ["INVOICE:EGL/2026/118"]
    assert duplicate_keys(DocType.TECH_PACK, refs) == ["STYLE:FX-1001"]
    assert duplicate_keys(DocType.OTHER, refs) == []


# --- look-alikes found with the ERP Agent's sample files -------------------------------------------
CONTAINER_PACKING_LIST = sheet(
    ["TO:"],
    ["STYLE :", "FX-1001"],
    ["PO NO :", "4501234567"],
    [
        "STYLE",
        "CTN NO",
        "CTN QTY",
        "COLOR",
        "QTY(PCS) PER CTN",
        "ORDER QTY",
        "NET WHT (LBS)",
        "GRS. WHT (LBS)",
    ],
    ["FX-1001", "1", "41", "NAVY", "24", "1000", "10.9", "12.9"],
)


def test_a_container_packing_list_is_not_an_order() -> None:
    """It has styles, colours and an "order qty" column like an order; reading it as one made 18
    wrong drafts."""
    result = classify(CONTAINER_PACKING_LIST)
    assert result.doc_type is DocType.COMMERCIAL_DOCUMENT
    assert result.detail == "Packing list"
    assert DocType.SALES_ORDER_EXCEL not in {c.doc_type for c in result.candidates}


def test_order_with_a_carton_quantity_column_is_still_an_order() -> None:
    doc = sheet(
        ["Buyer PO", "Style", "Colour", "Size", "Qty", "CTN QTY", "FOB Price", "Ship Date"],
        ["4501234567", "FX-1001", "NAVY", "M", "1200", "50", "4.25", "2026-05-15"],
    )
    assert classify(doc).doc_type is DocType.SALES_ORDER_EXCEL


@pytest.mark.parametrize("reference", ["Proforma Invoice NO. & DATE:", "PROFORMA INVOICE NO: PI/26/7"])
def test_a_factory_invoice_that_names_its_proforma_is_not_an_order(reference: str) -> None:
    text = (
        "COMMERCIAL INVOICE\nManufacturer / Exporter Invoice No. DATE:\nEXAMPLE GARMENTS LTD. EGL/26/118\n"
        f"GAZIPUR, BANGLADESH. {reference}\nFOR ACCOUNT & RISK OF MESSERS: FORTUNEX LIMITED\n"
        "PO NO: 4501234567 Style FX-1001 Quantity 1200 Unit Price 4.25 FOB"
    )
    result = classify(pdf(text))
    assert result.doc_type is DocType.FACTORY_INVOICE


def test_a_buyers_proforma_is_still_an_order() -> None:
    text = "PROFORMA INVOICE PI No : ZZ27\nFalabella\nImport REF No : 1\nStyle No. QTY\n"
    text += "Commercial invoice: 3 copies"
    assert classify(pdf(text)).doc_type is DocType.BUYER_PO


@pytest.mark.parametrize(
    "header",
    [
        [
            "Customer",
            "Style No.",
            "Delivery Date",
            "Brand",
            "SKU/Color Name",
            "Mother SKU",
            "UPC",
            "Prepack UPC",
        ],
        [
            "Brand",
            "Style No",
            "Garment Qty",
            "Color",
            "Fabric Color",
            "Mill",
            "Consumption",
            "Total Required",
        ],
    ],
    ids=["barcode list", "fabric booking"],
)
def test_label_and_booking_lists_are_not_tech_packs(header: list[str]) -> None:
    result = classify(sheet(header, ["x"] * len(header)))
    assert result.needs_review
    assert result.candidates == ()
