"""Turn a stored file into page texts and cell grids (guide §2, READ stage).

Readers only read data: nothing in a file is executed, macros included. Every reader is capped
(pages, rows, columns, characters) so a large or hostile file cannot exhaust the worker. Pages
without a text layer are marked ``needs_ocr``; the pipeline sends them to the OCR service.
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from fortunex.platform.documents.domain.classification import DocumentText, Sheet
from fortunex.platform.documents.domain.rules import (
    MAX_PAGES,
    MAX_SHEET_COLS,
    MAX_SHEET_ROWS,
    MAX_TEXT_CHARS,
    MIN_PAGE_TEXT,
    FileKind,
    sniff,
)

BLANK_ROWS_STOP = 5000
MAX_IMAGE_PIXELS = 120_000_000


class UnreadableFile(Exception):
    """The file is stored but its text cannot be read (password, damaged, legacy format)."""


@dataclass(slots=True)
class Page:
    no: int
    text: str
    source: str = "text"  # text | ocr | none
    needs_ocr: bool = False


@dataclass(slots=True)
class ReadResult:
    kind: FileKind
    pages: list[Page] = field(default_factory=list)
    sheets: list[Sheet] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ocr_pages(self) -> list[int]:
        return [p.no for p in self.pages if p.needs_ocr]

    @property
    def char_count(self) -> int:
        return sum(len(p.text) for p in self.pages) + sum(
            len(c) for s in self.sheets for r in s.rows for c in r
        )

    def as_document_text(self, name: str) -> DocumentText:
        return DocumentText(name, self.kind, [p.text for p in self.pages if p.text], list(self.sheets))

    def as_json(self) -> dict[str, Any]:
        return {
            "format": "text.v1",
            "kind": self.kind.value,
            "pages": [
                {"no": p.no, "text": p.text, "source": p.source, "needs_ocr": p.needs_ocr} for p in self.pages
            ],
            "sheets": [{"name": s.name, "rows": s.rows} for s in self.sheets],
            "notes": self.notes,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ReadResult:
        return cls(
            FileKind(data["kind"]),
            [
                Page(p["no"], p["text"], p.get("source", "text"), p.get("needs_ocr", False))
                for p in data["pages"]
            ],
            [Sheet(s["name"], s["rows"]) for s in data["sheets"]],
            list(data.get("notes", [])),
        )


# --- cell values -----------------------------------------------------------------------------------
def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return (
            value.date().isoformat()
            if value.time() == time(0)
            else value.isoformat(sep=" ", timespec="minutes")
        )
    if isinstance(value, date):
        return value.isoformat()
    lines = [re.sub(r"[ \t\f\v ]+", " ", ln).strip() for ln in str(value).replace("\r", "\n").split("\n")]
    return "\n".join(ln for ln in lines if ln)


class _Budget:
    """Character budget for the whole file."""

    def __init__(self, notes: list[str]) -> None:
        self.left = MAX_TEXT_CHARS
        self.notes = notes
        self.spent = False

    def take(self, text: str) -> str:
        if len(text) <= self.left:
            self.left -= len(text)
            return text
        if not self.spent:
            self.notes.append(f"Only the first {MAX_TEXT_CHARS:,} characters were read.")
            self.spent = True
        part, self.left = text[: self.left], 0
        return part


def _grid(name: str, rows: Iterable[Iterable[Any]], notes: list[str], budget: _Budget) -> Sheet | None:
    out: list[list[str]] = []
    blank = 0
    wide = False
    for raw in rows:
        cells = [cell_text(v) for v in list(raw)[: MAX_SHEET_COLS + 1]]
        if len(cells) > MAX_SHEET_COLS:
            cells, wide = cells[:MAX_SHEET_COLS], True
        if any(cells):
            blank = 0
        else:
            blank += 1
            if blank >= BLANK_ROWS_STOP:
                break
        if len(out) >= MAX_SHEET_ROWS:
            notes.append(f"Sheet '{name}': only the first {MAX_SHEET_ROWS:,} rows were read.")
            break
        out.append([budget.take(c) for c in cells])
        if budget.left == 0:
            break
    while out and not any(out[-1]):
        out.pop()
    if wide:
        notes.append(f"Sheet '{name}': only the first {MAX_SHEET_COLS} columns were read.")
    if not out:
        return None
    width = max(len(r) for r in out)
    return Sheet(name[:100], [r + [""] * (width - len(r)) for r in out])


# --- readers per kind ------------------------------------------------------------------------------
def _read_pdf(path: Path, result: ReadResult, budget: _Budget) -> None:
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        with pdfplumber.open(path) as pdf:
            total = len(pdf.pages)
            if total > MAX_PAGES:
                result.notes.append(f"Only the first {MAX_PAGES} of {total} pages were read.")
            for i, page in enumerate(pdf.pages[:MAX_PAGES], start=1):
                text = page.extract_text() or ""
                scanned = len(text.strip()) < MIN_PAGE_TEXT and (bool(page.images) or not text.strip())
                result.pages.append(
                    Page(i, budget.take(text.strip()), "none" if scanned else "text", scanned)
                )
                page.close()  # frees the page's parsed objects
    except PDFPasswordIncorrect as exc:
        raise UnreadableFile("The PDF has a password. Upload a copy without it.") from exc
    except Exception as exc:  # pdfminer raises many types for damaged files
        if "password" in str(exc).lower() or "encrypt" in type(exc).__name__.lower():
            raise UnreadableFile("The PDF has a password. Upload a copy without it.") from exc
        raise UnreadableFile(f"The PDF could not be read ({type(exc).__name__}). It may be damaged.") from exc


def _read_xlsx(path: Path, result: ReadResult, budget: _Budget) -> None:
    from openpyxl import load_workbook

    # openpyxl refuses a path without an Excel extension, and stored files have no name: give it the
    # open file. The kind was already checked by content when the file was taken in.
    with open(path, "rb") as f:
        try:
            wb = load_workbook(f, read_only=True, data_only=True, keep_links=False)
        except Exception as exc:
            raise UnreadableFile(f"The workbook could not be opened ({type(exc).__name__}).") from exc
        try:
            for ws in wb.worksheets:
                sheet = _grid(ws.title, ws.iter_rows(values_only=True), result.notes, budget)
                if sheet:
                    result.sheets.append(sheet)
        finally:
            wb.close()


def _html_rows(text: str) -> list[list[str]]:
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", text, re.S | re.I)[: MAX_SHEET_ROWS + 1]:
        cells: list[str] = []
        for m in re.finditer(r"<t([dh])([^>]*)>(.*?)</t[dh]>", tr, re.S | re.I):
            value = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(3)))).strip()
            cells.append(value)
            span = re.search(r'colspan\s*=\s*"?(\d+)', m.group(2), re.I)
            cells.extend([""] * min(int(span.group(1)) - 1, MAX_SHEET_COLS) if span else [])
        rows.append(cells)
    return rows


def _read_xls(path: Path, result: ReadResult, budget: _Budget) -> None:
    with open(path, "rb") as f:
        head = f.read(4096)
    if sniff(head).container == "text":  # old ERP reports: HTML or text saved with an .xls name
        text = path.read_text(encoding="utf-8", errors="replace")
        rows = (
            _html_rows(text)
            if re.search(r"<table|<html", text[:5000], re.I)
            else list(csv.reader(io.StringIO(text), "excel-tab"))
        )
        sheet = _grid("Sheet1", rows, result.notes, budget)
        if sheet:
            result.sheets.append(sheet)
        return
    import xlrd

    try:
        wb = xlrd.open_workbook(str(path), on_demand=True)
    except Exception as exc:
        raise UnreadableFile("The .xls file could not be opened. Save it as .xlsx and upload that.") from exc
    try:
        for sh in wb.sheets():
            rows = []
            for r in range(min(sh.nrows, MAX_SHEET_ROWS + 1)):
                row: list[Any] = []
                for c in range(min(sh.ncols, MAX_SHEET_COLS + 1)):
                    cell = sh.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate.xldate_as_datetime(cell.value, wb.datemode))
                            continue
                        except (ValueError, xlrd.xldate.XLDateError):
                            pass
                    row.append(cell.value)
                rows.append(row)
            sheet = _grid(sh.name, rows, result.notes, budget)
            if sheet:
                result.sheets.append(sheet)
    finally:
        wb.release_resources()


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _read_csv(path: Path, result: ReadResult, budget: _Budget) -> None:
    text = _decode(path.read_bytes()[: MAX_TEXT_CHARS * 2])
    try:
        dialect: Any = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    sheet = _grid("CSV", csv.reader(io.StringIO(text), dialect), result.notes, budget)
    if sheet:
        result.sheets.append(sheet)


def _read_docx(path: Path, result: ReadResult, budget: _Budget) -> None:
    import docx

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise UnreadableFile(f"The Word document could not be opened ({type(exc).__name__}).") from exc
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    lines = list(paragraphs)
    for n, table in enumerate(document.tables, start=1):
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        sheet = _grid(f"Table {n}", rows, result.notes, budget)
        if sheet:
            result.sheets.append(sheet)
            lines.extend(" | ".join(c for c in r if c) for r in sheet.rows)
    result.pages.append(Page(1, budget.take("\n".join(lines))))


def _read_rtf(path: Path, result: ReadResult, budget: _Budget) -> None:
    from fortunex.platform.documents.reading import rtf

    raw = path.read_bytes().decode("latin-1")  # RTF is 7-bit; other bytes are escaped as \'hh
    lines, tables = rtf.parse(raw)
    for n, rows in enumerate(tables, start=1):
        sheet = _grid(f"Table {n}", rows, result.notes, budget)
        if sheet:
            result.sheets.append(sheet)
    text = "\n".join(lines + ["\t".join(r) for t in tables for r in t])
    result.pages.append(Page(1, budget.take(text)))


def _read_image(path: Path, result: ReadResult, budget: _Budget) -> None:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(path) as image:
            image.verify()  # structure check without decoding all pixels
            frames = getattr(image, "n_frames", 1)
    except Image.DecompressionBombError as exc:
        raise UnreadableFile("The image is too large to read.") from exc
    except Exception as exc:  # Pillow cannot open HEIF without a plugin; OCR still reads it
        with open(path, "rb") as f:
            is_heif = sniff(f.read(4096)).detail == "heif"  # by content: stored files have no extension
        if not is_heif:
            raise UnreadableFile(f"The image could not be opened ({type(exc).__name__}).") from exc
        frames = 1
    for n in range(1, min(frames, MAX_PAGES) + 1):
        result.pages.append(Page(n, "", "none", needs_ocr=True))


def _unreadable_doc(path: Path, result: ReadResult, budget: _Budget) -> None:
    raise UnreadableFile(
        "Old Word (.doc) files are stored but not read. Save it as .docx to have it recognised."
    )


_READERS = {
    FileKind.PDF: _read_pdf,
    FileKind.XLSX: _read_xlsx,
    FileKind.XLS: _read_xls,
    FileKind.CSV: _read_csv,
    FileKind.DOCX: _read_docx,
    FileKind.DOC: _unreadable_doc,
    FileKind.RTF: _read_rtf,
    FileKind.IMAGE: _read_image,
}


def read_file(path: Path, kind: FileKind) -> ReadResult:
    """Read ``path``. Raises :class:`UnreadableFile` when the text cannot be read at all."""
    reader = _READERS.get(kind)
    if reader is None:
        raise UnreadableFile(f"{kind.value} files are containers; their files are read one by one.")
    result = ReadResult(kind)
    reader(path, result, _Budget(result.notes))
    return result
