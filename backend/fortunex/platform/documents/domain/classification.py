"""Rule-based document classification (guide §1.2), framework-free.

The evidence rules come from the ERP Automation Hub (``workflows.detect`` and each reader's
``is_*`` recogniser). Here they are scored and explained instead of answering yes or no. Every
rule that fires adds evidence to one document type, with a reason a person can read. The best
type wins when it scores at least ``AUTO_THRESHOLD`` and leads the runner-up by ``MIN_LEAD``;
otherwise the document needs a person. AI Platform Core adds a model classifier behind the
same result shape for what the rules cannot place. It runs only after these rules.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from fortunex.docintel.values import is_commercial_invoice, is_packing_header, is_proforma_title
from fortunex.platform.documents.domain.rules import FileKind


class DocType(StrEnum):
    BUYER_PO = "BUYER_PO"
    SALES_ORDER_EXCEL = "SALES_ORDER_EXCEL"
    COST_SHEET = "COST_SHEET"
    TECH_PACK = "TECH_PACK"
    PACKING_INSTRUCTION = "PACKING_INSTRUCTION"
    FACTORY_INVOICE = "FACTORY_INVOICE"
    SHIPMENT_ADVICE = "SHIPMENT_ADVICE"
    COMMERCIAL_DOCUMENT = "COMMERCIAL_DOCUMENT"
    OTHER = "OTHER"


AUTO_THRESHOLD = 0.70
MIN_LEAD = 0.15
RULES_VERSION = "rules-2"

#: Reference kinds whose shared value makes two documents of these types possible duplicates.
DUPLICATE_KEYS: dict[DocType, frozenset[str]] = {
    DocType.BUYER_PO: frozenset({"PO"}),
    DocType.SALES_ORDER_EXCEL: frozenset({"PO"}),
    DocType.FACTORY_INVOICE: frozenset({"INVOICE"}),
    DocType.SHIPMENT_ADVICE: frozenset({"CONTAINER"}),
    DocType.COMMERCIAL_DOCUMENT: frozenset({"BL", "LC", "INVOICE"}),
    DocType.COST_SHEET: frozenset({"STYLE"}),
    DocType.TECH_PACK: frozenset({"STYLE"}),
    DocType.PACKING_INSTRUCTION: frozenset({"STYLE", "PO"}),
}
#: Types that describe the same business document and so are compared with each other.
DUPLICATE_FAMILY: dict[DocType, frozenset[DocType]] = {
    DocType.BUYER_PO: frozenset({DocType.BUYER_PO, DocType.SALES_ORDER_EXCEL}),
    DocType.SALES_ORDER_EXCEL: frozenset({DocType.BUYER_PO, DocType.SALES_ORDER_EXCEL}),
}


@dataclass(frozen=True, slots=True)
class Sheet:
    name: str
    rows: list[list[str]]


@dataclass(frozen=True, slots=True)
class DocumentText:
    """What the reader found: page texts for documents, cell grids for spreadsheets."""

    name: str
    kind: FileKind
    pages: list[str] = field(default_factory=list)
    sheets: list[Sheet] = field(default_factory=list)

    def text(self, limit: int = 60_000) -> str:
        parts = list(self.pages)
        for sheet in self.sheets:
            parts.extend(" | ".join(c for c in row if c) for row in sheet.rows[:400])
        return "\n".join(parts)[:limit]


@dataclass(frozen=True, slots=True)
class Candidate:
    doc_type: DocType
    score: float
    reasons: tuple[str, ...]
    detail: str = ""  # buyer format or commercial document kind


@dataclass(frozen=True, slots=True)
class Classification:
    doc_type: DocType | None  # None: a person must decide
    confidence: float
    candidates: tuple[Candidate, ...]
    references: tuple[str, ...]  # "KIND:VALUE", e.g. "PO:4501234567"
    detail: str = ""
    rules_version: str = RULES_VERSION

    @property
    def needs_review(self) -> bool:
        return self.doc_type is None

    def as_json(self) -> dict[str, object]:
        return {
            "rules_version": self.rules_version,
            "doc_type": self.doc_type.value if self.doc_type else None,
            "confidence": round(self.confidence, 2),
            "detail": self.detail,
            "candidates": [
                {
                    "doc_type": c.doc_type.value,
                    "score": round(c.score, 2),
                    "detail": c.detail,
                    "reasons": list(c.reasons),
                }
                for c in self.candidates
            ],
        }


# --- evidence helpers ------------------------------------------------------------------------------
class _Evidence:
    def __init__(self) -> None:
        self.score = 0.0
        self.reasons: list[str] = []
        self.detail = ""

    def add(self, weight: float, reason: str) -> None:
        self.score += weight
        self.reasons.append(reason)

    def floor(self, value: float, reason: str, detail: str = "") -> None:
        """Strong evidence: the score is at least ``value``."""
        if value > self.score:
            self.score = value
        self.reasons.append(reason)
        if detail and not self.detail:
            self.detail = detail


def _key(text: str) -> str:
    return re.sub(r"[\s_\-./]+", "", text.upper())


@dataclass(frozen=True, slots=True)
class _View:
    """Prepared views of the document text used by every rule."""

    doc: DocumentText
    upper: str
    top: str  # first ~3,000 characters of the document, upper case
    top_cells: frozenset[str]  # keys of the cells in the first 15 rows of the first sheets
    header_rows: tuple[tuple[str, ...], ...]  # upper-case cells of the first 40 rows of each sheet
    name: str

    @property
    def tabular(self) -> bool:
        return self.doc.kind in (FileKind.XLSX, FileKind.XLS, FileKind.CSV)

    @property
    def commercial_invoice(self) -> bool:
        """Titled COMMERCIAL INVOICE. One that cites a proforma invoice number is still an invoice."""
        if self.tabular and "COMMERCIALINVOICE" in self.top_cells:
            return not any(is_proforma_title(c) for c in self.top_cells)
        return is_commercial_invoice(self.top)


def _view(doc: DocumentText) -> _View:
    upper = doc.text().upper()
    top = "\n".join(doc.pages)[:3000].upper() if doc.pages else upper[:3000]
    top_cells: set[str] = set()
    headers: list[tuple[str, ...]] = []
    for sheet in doc.sheets[:4]:
        for row in sheet.rows[:15]:
            top_cells.update(_key(c) for c in row if c)
        headers.extend(tuple(c.upper().strip() for c in row) for row in sheet.rows[:40])
    return _View(doc, upper, top, frozenset(top_cells), tuple(headers), doc.name.upper())


# --- per-type rules --------------------------------------------------------------------------------
_PO_TITLE = re.compile(r"\bPURCHASE\s+ORDER\b|\bP\.?\s?O\.?\s*#|\bPO\s+(NO|NUMBER)\b|\bORDER\s+NO\b")
_ORDER_WORDS = (
    (re.compile(r"\bQ(UAN)?TY\b|\bQUANTITY\b"), "quantities"),
    (re.compile(r"\b(SHIP|DELIVERY|DELY\.?|EX[- ]?FACTORY|DUE)\s*DATE\b|\bETD\b"), "ship or delivery dates"),
    (re.compile(r"\bSTYLE\b|\bARTICLE\b"), "styles"),
    (re.compile(r"\b(UNIT\s*PRICE|FOB|COST\s*PRICE|PRICE)\b"), "prices"),
    (re.compile(r"\bSIZE"), "sizes"),
)


def _all(*needles: str, within: int | None = None) -> Callable[[str], bool]:
    return lambda t: all(n in (t[:within] if within else t) for n in needles)


#: Buyer layouts the Hub has fixed-layout readers for (``workflows.FIXED`` and each ``is_*``).
_BUYER_FORMATS: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("Wal-Mart import PO", _all("IMPORT PURCHASE ORDER", within=3000)),
    (
        "SPARC Group (Infor Nexus)",
        lambda t: "SPARC GROUP LLC PURCHASE ORDER AS OF" in t[:600] and "INFOR NEXUS" in t,
    ),
    ("Aeropostale", _all("AEROPOSTALE", "PURCHASE ORDER", within=3000)),
    ("Lucky Brand", _all("LUCKY OPCO LLC", "FINISHED GOODS", within=2500)),
    ("Arvind", lambda t: _all("ARVIND", "PURCHASE ORDER", within=2500)(t) and "MATERIAL / EAN" in t),
    ("Wrogn", _all("WROGN PRIVATE LIMITED", "PO NO PO-", within=2500)),
    ("Turtle", _all("TURTLE LIMITED PURCHASE ORDER NOTE", within=2500)),
    (
        "Falabella proforma",
        lambda t: _all("PROFORMA INVOICE", "PI NO")(t) and ("FALABELLA" in t or "IMPORT REF" in t),
    ),
    (
        "Falabella PO",
        lambda t: t.lstrip().startswith("PURCHASE ORDER") and _all("FALABELLA TRADING", "ORDER NO.:")(t),
    ),
    ("Cencosud proforma", _all("CENCOSUD", "PROFORMA")),
)


def _buyer_po(v: _View) -> _Evidence:
    e = _Evidence()
    for label, matches in _BUYER_FORMATS:
        if matches(v.upper):
            e.floor(0.95, f"Known buyer layout: {label}", detail=label)
            break
    if _PO_TITLE.search(v.top):
        e.add(0.5, "Purchase order title or PO number in the heading")
    elif "PROFORMA INVOICE" in v.top:
        e.add(0.45, "Buyer proforma invoice (a proforma from the buyer is an order)")
    if e.score:
        found = [label for rx, label in _ORDER_WORDS if rx.search(v.upper)]
        if found:
            e.add(min(0.08 * len(found), 0.35), "Order details: " + ", ".join(found))
    if v.tabular and not e.detail:
        e.score *= 0.6  # an order grid in a spreadsheet is a Sales Order Excel
    if v.commercial_invoice and not e.detail:
        e.add(-0.4, "Commercial invoice title (shipment, not an order)")
    if re.search(r"^\s*(PACKING LIST|BILL OF LADING)", v.top):
        e.add(-0.4, "Starts as a packing list or bill of lading")
    return e


_ORDER_COLS: dict[str, frozenset[str]] = {
    "po": frozenset({"BUYERPO", "PONO", "PONUMBER", "PO#", "PO", "BUYERPONO", "BUYERPONUMBER", "CUSTOMERPO"}),
    "order_no": frozenset({"ORDERNO", "BUYERORDERNO", "SONO", "ORDERNUMBER"}),
    "customer": frozenset({"PARTY", "CUSTOMER", "BUYER", "BUYERNAME", "CUSTOMERNAME", "BILLTO"}),
    "style": frozenset({"STYLENAME", "STYLE", "STYLENO", "STYLENUMBER", "STYLECODE", "ARTICLE", "ARTICLENO"}),
    "color": frozenset({"COLOR", "COLOUR", "COLORNAME", "COLOURNAME", "COLORWAY", "COLOURWAY"}),
    "size": frozenset({"SIZE", "SIZENAME"}),
    "qty": frozenset({"QUANTITY", "QTY", "ORDERQTY", "PCS", "ORDERQUANTITY", "QTYPCS"}),
    "price": frozenset(
        {"COSTPRICE", "PRICE", "UNITPRICE", "FOB", "FOBPRICE", "RATE", "FOB$", "PRICEUSD", "LDP"}
    ),
    "date": frozenset({"ORDERDATE", "PODATE", "DELIVERYDATE", "SHIPDATE", "EXFACTORYDATE", "ETD", "DUEDATE"}),
}
_UPC_KEYS = frozenset({"UPC", "PREPACKUPC", "EAN", "BARCODE", "GTIN", "HARDTAG", "MOTHERSKU"})
_BOOKING_KEYS = frozenset({"TOTALREQUIRED", "REQUIREDQTY", "TOTALREQUIREDQTY", "BOOKINGQTY", "TOTALBOOKING"})


def order_columns(row: Iterable[str]) -> dict[str, int]:
    """Roles of an order header row (Hub ``order_excel_reader._find_header``)."""
    keys = [_key(c) for c in row]
    cols: dict[str, int] = {}
    for role, names in _ORDER_COLS.items():
        for i, k in enumerate(keys):
            if k in names and i not in cols.values():
                cols[role] = i
                break
    return cols


def _sales_order_excel(v: _View) -> _Evidence:
    e = _Evidence()
    if not v.tabular:
        return e
    if v.commercial_invoice:
        e.reasons.append("Commercial invoice title: a factory invoice, not an order")
        return e
    for row in v.header_rows:
        cols = order_columns(row)
        if "style" in cols and "qty" in cols and ("size" in cols or "color" in cols) and len(cols) >= 4:
            if "po" not in cols and "order_no" not in cols and _UPC_KEYS & {_key(c) for c in row}:
                e.reasons.append("Barcode / UPC list for labels, not an order")
                return e
            if is_packing_header(row):
                e.reasons.append("Packing list: carton numbers or weights, not an order")
                return e
            e.floor(0.8, "Order grid: " + ", ".join(sorted(cols)))
            if "po" in cols or "order_no" in cols:
                e.add(0.1, "PO or order number column")
            return e
    return e


def _cost_sheet(v: _View) -> _Evidence:
    e = _Evidence()
    if any("COSTBREAKDOWN" in k for k in v.top_cells) or "COST BREAKDOWN" in v.top:
        e.floor(0.9, "Cost breakdown (CBD) title", detail="CBD")
    if "QUOTATION/COSTING ENTRY" in v.upper or (
        "COSTING NO" in v.upper and re.search(r"CMPT|CMT COST", v.upper)
    ):
        e.floor(0.9, "Old ERP costing print", detail="Old ERP costing")
    if (
        "LDP" in v.upper
        and "FABRIC" in v.upper
        and re.search(r"TRIM|ACCESSOR", v.upper)
        and re.search(r"\bFOB\b|\bCM\b", v.upper)
    ):
        e.floor(0.75, "LDP cost sheet with fabric and trim sections", detail="LDP")
    if not e.score and re.search(r"\bCOST\s*SHEET\b|\bCOSTING\b", v.top):
        e.add(0.5, "Costing title")
        if re.search(r"CONSUMPTION|\bCONS\b|WASTAGE|\bCM\b|\bFOB\b", v.upper):
            e.add(0.2, "Consumption, CM or FOB figures")
    return e


_STYLE_ID = re.compile(
    r"STYLE\s*#|STYLE NO|PRODUCT NUMBER|PLM PRODUCT|STYLE NAME|^STYLE:\s|SEASON/YEAR", re.M
)
_TECH_EXTRAS = re.compile(
    r"POINT OF MEASURE|\bPOM\b|MEASUREMENT|GRADING|SPEC SHEET|TECH\s*PACK|CONSTRUCTION DETAIL"
)


def _is_label_or_booking_list(v: _View) -> bool:
    """A barcode list for labels, or a fabric or trim booking: a grid with one row per style and colour
    that also names fabrics and brands, but specifies nothing."""
    for row in v.header_rows:
        keys = {_key(c) for c in row}
        if keys & _ORDER_COLS["style"] and (len(keys & _UPC_KEYS) >= 2 or keys & _BOOKING_KEYS):
            return True
    return False


def _tech_pack(v: _View) -> _Evidence:
    e = _Evidence()
    if v.tabular and _is_label_or_booking_list(v):
        return e
    if _STYLE_ID.search(v.upper) and re.search(r"FABRIC|SEASON|CUSTOMER|\bBOM\b|COLOU?RWAY", v.upper):
        e.floor(0.75, "Style identification with fabric, season, BOM or colourway details")
        extras = set(_TECH_EXTRAS.findall(v.upper))
        if extras:
            e.add(min(0.1 * len(extras), 0.2), "Measurement or specification sections")
    if re.search(r"TECH\s*PACK|TECHPACK", v.name):
        e.add(0.15, "File name says tech pack")
    if _PO_TITLE.search(v.top) or "COST BREAKDOWN" in v.top:
        e.add(-0.4, "Order or costing title (those also name styles and fabrics)")
    return e


def _packing_instruction(v: _View) -> _Evidence:
    e = _Evidence()
    markers = ("PACKING DETAILS", "PACKING INSTRUCTION", "VENDOR PACK")
    cells = " ".join(" ".join(row) for row in v.header_rows[:60])
    if any(m in v.top or m in cells for m in markers):
        e.floor(0.85, "Packing instruction heading")
    elif "PACKING INSTRUCTION" in v.name:
        e.floor(0.7, "File name says packing instruction")
    if re.search(r"^\s*PACKING LIST", v.top):
        e.add(-0.5, "Packing list (a shipment document)")
    return e


_CONTAINER_HEAD = re.compile(r"^(CONTAINER|CONT|CNTR)\.?\s*(NO|NUMBER)?\.?$")


def _shipment_advice(v: _View) -> _Evidence:
    e = _Evidence()
    if v.tabular:
        for row in v.header_rows:
            if any(_CONTAINER_HEAD.match(c) for c in row if c) and any(
                c.startswith("SEAL") for c in row if c
            ):
                e.floor(0.9, "Container and seal columns")
                break
    if re.search(r"\bSHIPP?(ING|MENT)\s+ADVICE\b", v.top):
        e.floor(0.75, "Shipment advice title")
    return e


_SHIPPER_LABEL = re.compile(r"(SHIPPER\s*/\s*MANUFACTURER|MANUFACTURER|SHIPPER|EXPORTER|BENEFICIARY)\s*[:/]?")
_APPLICANT = re.compile(
    r"FOR ACCOUNT\s+((AND|&)\s*RISK\s+)?OF|APPLICANT|CONSIGNEE|NOTIFY|BUYER|SOLD TO|BILL TO"
)


def _shipper_is_fortunex(top: str) -> bool | None:
    """True / False when a shipper block names / does not name Fortunex; None without a shipper block."""
    m = _SHIPPER_LABEL.search(top)
    if not m:
        return None
    block = top[m.end() : m.end() + 160]
    other_party = _APPLICANT.search(block)  # the shipper block ends where the buyer's begins
    return "FORTUNEX" in (block[: other_party.start()] if other_party else block)


def _invoices(v: _View) -> tuple[_Evidence, _Evidence]:
    """Factory invoice versus Fortunex's own commercial invoice."""
    factory, own = _Evidence(), _Evidence()
    if not v.commercial_invoice or re.match(r"\s*(PACKING LIST|BILL OF LADING)", v.top):
        return factory, own
    shipper_is_us = _shipper_is_fortunex(v.top)
    if shipper_is_us is True:
        own.floor(0.85, "Commercial invoice issued by Fortunex", detail="Fortunex commercial invoice")
    elif shipper_is_us is False and "FORTUNEX" in v.upper:
        factory.floor(0.85, "Commercial invoice from a factory to Fortunex")
    elif "FORTUNEX" in v.upper and _APPLICANT.search(v.top):
        factory.floor(0.75, "Commercial invoice addressed to Fortunex")
    else:
        factory.add(0.45, "Commercial invoice title")
        own.add(0.3, "Commercial invoice title")
    return factory, own


_COMMERCIAL_TITLES = (
    (re.compile(r"\bBILL OF LADING\b|\bSEA ?WAYBILL\b|\bB/L NO"), "Bill of lading"),
    (re.compile(r"\bAIR ?WAYBILL\b|\bAWB NO"), "Air waybill"),
    (re.compile(r"FORWARDER'?S CARGO RECEIPT|\bFCR\b"), "Forwarder's cargo receipt"),
    (
        re.compile(r"\bDOCUMENTARY CREDIT\b|\bLETTER OF CREDIT\b|\bMT\s?700\b|\bL/C AMENDMENT\b"),
        "Letter of credit",
    ),
    (re.compile(r"CERTIFICATE OF ORIGIN|\bFORM A\b|\bGSP\b|STATEMENT ON ORIGIN"), "Certificate of origin"),
    (re.compile(r"INSPECTION CERTIFICATE|FINAL INSPECTION REPORT"), "Inspection certificate"),
    (re.compile(r"BENEFICIARY'?S? CERTIFICATE"), "Beneficiary certificate"),
    (re.compile(r"INSURANCE (CERTIFICATE|POLICY)"), "Insurance certificate"),
    (re.compile(r"\bBILL OF EXCHANGE\b"), "Bill of exchange"),
    (re.compile(r"^\s*PACKING LIST\b|\bPACKING LIST\s*(NO|#)"), "Packing list"),
)


def _commercial(v: _View, own_invoice: _Evidence, shipment: _Evidence) -> _Evidence:
    e = own_invoice
    packed = v.tabular and not v.commercial_invoice and not shipment.score
    if packed and any(is_packing_header(row) for row in v.header_rows):
        e.floor(0.85, "Packing list: carton numbers or weights", detail="Packing list")
    for rx, label in _COMMERCIAL_TITLES:
        if rx.search(v.top):
            e.floor(0.8, f"{label} title", detail=label)
            break
    return e


# --- references ------------------------------------------------------------------------------------
_ID = r"([A-Z0-9][A-Z0-9\-/]{2,24})"
_REFERENCE_PATTERNS = (
    ("PO", re.compile(r"\b(?:P\.?\s?O\.?|PURCHASE\s+ORDER|ORDER)\s*(?:NO\.?|NUMBER|#)\s*[:#.]?\s*" + _ID)),
    ("INVOICE", re.compile(r"\bINV(?:OICE)?\.?\s*(?:NO\.?|NUMBER|#)\s*[:#.]?\s*" + _ID)),
    ("STYLE", re.compile(r"\bSTYLE\s*(?:NO\.?|#|NUMBER|CODE)\s*[:#.]?\s*" + _ID)),
    ("LC", re.compile(r"\b(?:L/?C|DOCUMENTARY\s+CREDIT|CREDIT)\s*(?:NO\.?|NUMBER)\s*[:#.]?\s*" + _ID)),
    ("BL", re.compile(r"\b(?:B/?L|BILL\s+OF\s+LADING)\s*(?:NO\.?|NUMBER)\s*[:#.]?\s*" + _ID)),
)
_CONTAINER = re.compile(r"\b([A-Z]{3}[UJZ])\s?(\d{6})(\d)\b")
MAX_REFERENCES = 50
_REF_COLUMNS = {"po": "PO", "order_no": "PO", "style": "STYLE"}


def container_check_digit_ok(owner: str, serial: str, digit: str) -> bool:
    """ISO 6346 check digit of a container number (e.g. CSQU 305438 3)."""
    values = []
    for ch in owner + serial:
        if ch.isdigit():
            values.append(int(ch))
        else:
            n = 10 + ord(ch) - ord("A")
            values.append(n + (n - 1) // 10)  # 11, 22, 33 are skipped
    total = sum(val * (2**i) for i, val in enumerate(values))
    return total % 11 % 10 == int(digit)


_DATE = re.compile(r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}")


def _usable(value: str) -> bool:
    """A reference has a digit and is not a date (a long plain number such as a PO is kept)."""
    return any(ch.isdigit() for ch in value) and not _DATE.fullmatch(value)


def find_references(doc: DocumentText) -> tuple[str, ...]:
    text = doc.text(limit=200_000).upper()
    refs: dict[str, None] = {}
    for kind, rx in _REFERENCE_PATTERNS:
        for m in rx.finditer(text):
            value = m.group(1).strip("-/")
            if _usable(value):
                refs[f"{kind}:{value}"] = None
    for m in _CONTAINER.finditer(text):
        if container_check_digit_ok(m.group(1), m.group(2), m.group(3)):
            refs[f"CONTAINER:{m.group(1)}{m.group(2)}{m.group(3)}"] = None
    for sheet in doc.sheets:
        for i, row in enumerate(sheet.rows[:40]):
            cols = order_columns(row)
            picks = {role: col for role, col in cols.items() if role in _REF_COLUMNS}
            if "qty" in cols and picks:
                for data in sheet.rows[i + 1 : i + 2000]:
                    for role, col in picks.items():
                        value = data[col].strip().upper() if col < len(data) else ""
                        if value and len(value) <= 25 and _usable(value):
                            refs[f"{_REF_COLUMNS[role]}:{value}"] = None
                break
    return tuple(sorted(refs)[:MAX_REFERENCES])


# --- classifier ------------------------------------------------------------------------------------
def classify(doc: DocumentText) -> Classification:
    v = _view(doc)
    factory, own = _invoices(v)
    shipment = _shipment_advice(v)
    evidence = {
        DocType.BUYER_PO: _buyer_po(v),
        DocType.SALES_ORDER_EXCEL: _sales_order_excel(v),
        DocType.COST_SHEET: _cost_sheet(v),
        DocType.TECH_PACK: _tech_pack(v),
        DocType.PACKING_INSTRUCTION: _packing_instruction(v),
        DocType.SHIPMENT_ADVICE: shipment,
        DocType.FACTORY_INVOICE: factory,
        DocType.COMMERCIAL_DOCUMENT: _commercial(v, own, shipment),
    }
    candidates = sorted(
        (
            Candidate(t, round(min(max(e.score, 0.0), 0.99), 4), tuple(e.reasons), e.detail)
            for t, e in evidence.items()
            if e.score > 0
        ),
        key=lambda c: c.score,
        reverse=True,
    )[:3]
    references = find_references(doc)
    if not candidates:
        return Classification(None, 0.0, (), references)
    best = candidates[0]
    runner_up = candidates[1].score if len(candidates) > 1 else 0.0
    decided = best.score >= AUTO_THRESHOLD and best.score - runner_up >= MIN_LEAD
    return Classification(
        best.doc_type if decided else None, best.score, tuple(candidates), references, best.detail
    )


def duplicate_keys(doc_type: DocType, references: Iterable[str]) -> list[str]:
    """The references that make another document of the same family a possible duplicate."""
    kinds = DUPLICATE_KEYS.get(doc_type, frozenset())
    return sorted(r for r in references if r.split(":", 1)[0] in kinds)
