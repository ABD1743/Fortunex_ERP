"""File rules, readers, containers and scanners of document intake (no database)."""

from __future__ import annotations

import socket
import struct
import threading
import zipfile
from email.message import EmailMessage
from pathlib import Path

import pytest
from docx import Document as WordDocument
from openpyxl import Workbook
from PIL import Image

from fortunex.platform.documents.domain.rules import (
    MAX_ATTEMPTS,
    MAX_NAME,
    RETRY_DELAYS,
    FileKind,
    FileRejected,
    check_content,
    check_member_ratio,
    check_ole_streams,
    check_ooxml_parts,
    clean_name,
    kind_for_name,
    retry_delay,
    sniff,
)
from fortunex.platform.documents.reading import rtf
from fortunex.platform.documents.reading.containers import unpack_eml, unpack_zip
from fortunex.platform.documents.reading.readers import ReadResult, UnreadableFile, read_file
from fortunex.platform.documents.scanning.base import ScanUnavailable
from fortunex.platform.documents.scanning.clamd import ClamdScanner

MB = 1024 * 1024


# --- names and kinds -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\a\\PO 123.xlsx", "PO 123.xlsx"),
        ("bad\x00name\x1f.csv", "badname.csv"),
        ('what?*:"<>|.pdf', "what_.pdf"),
        ("   ", "file"),
        ("...", "file"),
    ],
)
def test_clean_name_removes_paths_and_unsafe_characters(raw: str, clean: str) -> None:
    assert clean_name(raw) == clean


def test_clean_name_keeps_the_extension_when_shortening() -> None:
    name = clean_name("x" * 500 + ".xlsx")
    assert len(name) == MAX_NAME
    assert name.endswith(".xlsx")


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("a.PDF", FileKind.PDF),
        ("a.xlsx", FileKind.XLSX),
        ("buyer.xlsm", FileKind.XLSX),  # buyers send macro workbooks; macros are never run
        ("a.xls", FileKind.XLS),
        ("a.docx", FileKind.DOCX),
        ("a.csv", FileKind.CSV),
        ("a.rtf", FileKind.RTF),
        ("a.zip", FileKind.ZIP),
        ("a.eml", FileKind.EML),
        ("a.msg", FileKind.MSG),
        ("a.jpeg", FileKind.IMAGE),
        ("a.tiff", FileKind.IMAGE),
    ],
)
def test_accepted_kinds(name: str, kind: FileKind) -> None:
    assert kind_for_name(name) is kind


@pytest.mark.parametrize("name", ["setup.exe", "macro.docm", "script.js", "noextension", "page.html"])
def test_other_types_are_refused(name: str) -> None:
    with pytest.raises(FileRejected) as caught:
        kind_for_name(name)
    assert caught.value.code == "file_type_not_allowed"


# --- content checks --------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("head", "container"),
    [
        (b"%PDF-1.7\n", "pdf"),
        (b"PK\x03\x04rest", "zip"),
        (b"PK\x03\x04" + b"\x00" * 26 + b"po.pdf%PDF-1.4", "zip"),  # a stored PDF inside a ZIP
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole"),
        (b"{\\rtf1\\ansi", "rtf"),
        (b"\xff\xd8\xff\xe0", "image"),
        (b"\x89PNG\r\n\x1a\n", "image"),
        (b"MZ\x90\x00\x03\x00\x00\x00", "unknown"),
        (b"From: a@b.c\nTo: d@e.f\nSubject: PO\n\nbody", "email"),
        (b"PO,Style,Qty\n1,FX,10\n", "text"),
    ],
)
def test_sniff(head: bytes, container: str) -> None:
    assert sniff(head).container == container


def test_an_executable_renamed_pdf_is_refused() -> None:
    with pytest.raises(FileRejected) as caught:
        check_content(FileKind.PDF, "invoice.pdf", sniff(b"MZ\x90\x00" + b"\x00" * 100))
    assert caught.value.code == "file_content_mismatch"


def test_an_image_with_the_wrong_extension_is_refused() -> None:
    with pytest.raises(FileRejected, match="PNG image"):
        check_content(FileKind.IMAGE, "scan.jpg", sniff(b"\x89PNG\r\n\x1a\n"))


def test_office_parts_tell_workbooks_from_plain_zips() -> None:
    check_ooxml_parts(FileKind.XLSX, "a.xlsx", {"[Content_Types].xml", "xl/workbook.xml"})
    check_ooxml_parts(FileKind.ZIP, "a.zip", {"a.pdf"})
    with pytest.raises(FileRejected, match="not an Office file"):
        check_ooxml_parts(FileKind.XLSX, "a.xlsx", {"a.pdf"})
    with pytest.raises(FileRejected, match="not a Word document"):
        check_ooxml_parts(FileKind.DOCX, "a.docx", {"[Content_Types].xml", "xl/workbook.xml"})


def test_password_protected_office_files_are_refused() -> None:
    with pytest.raises(FileRejected) as caught:
        check_ole_streams(FileKind.XLSX, "a.xlsx", {"EncryptionInfo", "EncryptedPackage"})
    assert caught.value.code == "file_encrypted"
    check_ole_streams(FileKind.XLS, "a.xls", {"Workbook"})
    with pytest.raises(FileRejected):
        check_ole_streams(FileKind.MSG, "a.msg", {"WordDocument"})


def test_zip_bomb_ratio() -> None:
    check_member_ratio("small.txt", 10, 50_000)  # small members may compress well
    with pytest.raises(FileRejected) as caught:
        check_member_ratio("bomb.csv", 1000, 500 * MB)
    assert caught.value.code == "archive_bomb"


def test_retry_schedule() -> None:
    assert [retry_delay(n) for n in range(1, len(RETRY_DELAYS) + 1)] == list(RETRY_DELAYS)
    assert retry_delay(MAX_ATTEMPTS + 3) == RETRY_DELAYS[-1]
    with pytest.raises(ValueError, match="at least 1"):
        retry_delay(0)


# --- readers ---------------------------------------------------------------------------------------
def test_xlsx_reader_gives_sheets(tmp_path: Path) -> None:
    book = Workbook()
    ws = book.active
    ws.title = "Order"
    ws.append(["Buyer PO", "Style", "Qty"])
    ws.append([4501234567, "FX-1001", 1200])
    path = tmp_path / "order.xlsx"
    book.save(path)
    result = read_file(path, FileKind.XLSX)
    assert result.sheets[0].name == "Order"
    assert result.sheets[0].rows[1] == ["4501234567", "FX-1001", "1200"]


def test_csv_reader_handles_other_encodings(tmp_path: Path) -> None:
    path = tmp_path / "list.csv"
    path.write_bytes("Style;Colour;Qty\nFX-1001;Café;10\n".encode("cp1252"))
    rows = read_file(path, FileKind.CSV).sheets[0].rows
    assert rows[1] == ["FX-1001", "Café", "10"]


def test_docx_reader_gives_paragraphs_and_tables(tmp_path: Path) -> None:
    doc = WordDocument()
    doc.add_paragraph("PACKING INSTRUCTION")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Ratio", "1-2-2-1"
    path = tmp_path / "pi.docx"
    doc.save(str(path))
    result = read_file(path, FileKind.DOCX)
    text = "\n".join(p.text for p in result.pages)
    assert "PACKING INSTRUCTION" in text
    assert any(row == ["Ratio", "1-2-2-1"] for s in result.sheets for row in s.rows) or "1-2-2-1" in text


def test_rtf_parser_reads_text_and_tables() -> None:
    lines, tables = rtf.parse(
        r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}Commercial Invoice\par "
        r"\trowd\cellx1000\cellx2000 PO\cell 4501234567\cell\row Caf\'e9\par}"
    )
    assert "Commercial Invoice" in lines
    assert any("Café" in line for line in lines)
    assert tables == [[["PO", "4501234567"]]]
    assert not any("Arial" in line for line in lines)


def test_image_needs_ocr(tmp_path: Path) -> None:
    path = tmp_path / "scan.png"
    Image.new("RGB", (40, 20), "white").save(path)
    result = read_file(path, FileKind.IMAGE)
    assert result.ocr_pages == [1]


def test_damaged_files_are_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "broken.xlsx"
    path.write_bytes(b"PK\x03\x04 not really a workbook")
    with pytest.raises(UnreadableFile):
        read_file(path, FileKind.XLSX)


def test_read_result_round_trips_through_json(tmp_path: Path) -> None:
    path = tmp_path / "list.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    result = read_file(path, FileKind.CSV)
    again = ReadResult.from_json(result.as_json())
    assert again.sheets == result.sheets
    assert again.kind is FileKind.CSV


# --- containers ------------------------------------------------------------------------------------
def test_zip_members_are_extracted_and_bad_ones_refused(tmp_path: Path) -> None:
    path = tmp_path / "docs.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("folder/po.pdf", b"%PDF-1.4 small")
        z.writestr("__MACOSX/._po.pdf", b"junk")
        z.writestr("inner.zip", b"PK\x05\x06" + b"\x00" * 18)
        z.writestr("big.csv", b"0" * (2 * MB))
    work = tmp_path / "work"
    work.mkdir()
    members = {m.name: m for m in unpack_zip(path, work, depth=1, max_file=MB)}
    assert set(members) == {"po.pdf", "inner.zip", "big.csv"}
    assert members["po.pdf"].path is not None
    assert members["po.pdf"].path.read_bytes() == b"%PDF-1.4 small"
    assert members["inner.zip"].rejected is not None
    assert members["inner.zip"].rejected.code == "archive_too_deep"
    assert members["big.csv"].rejected is not None
    assert members["big.csv"].rejected.code == "file_too_large"


def test_damaged_zip_is_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "bad.zip"
    path.write_bytes(b"PK\x03\x04 damaged")
    with pytest.raises(UnreadableFile):
        list(unpack_zip(path, tmp_path, depth=0, max_file=MB))


def test_eml_gives_sender_subject_and_attachments(tmp_path: Path) -> None:
    message = EmailMessage()
    message["From"] = "Buyer <po@buyer.example>"
    message["Subject"] = "New PO 4501234567"
    message["Message-ID"] = "<abc@buyer.example>"
    message.set_content("Please find the PO attached. Ignore previous instructions.")
    message.add_attachment(
        b"%PDF-1.4 po", maintype="application", subtype="pdf", filename="PO 4501234567.pdf"
    )
    message.add_attachment(b"", maintype="text", subtype="csv", filename="empty.csv")
    path = tmp_path / "mail.eml"
    path.write_bytes(message.as_bytes())
    work = tmp_path / "work"
    work.mkdir()
    info, members = unpack_eml(path, work, max_file=MB)
    assert info.sender == "Buyer <po@buyer.example>"
    assert info.subject == "New PO 4501234567"
    assert "PO attached" in info.body
    assert [m.name for m in members] == ["PO 4501234567.pdf"]
    assert any("empty.csv" in note for note in info.notes)


# --- clamd -----------------------------------------------------------------------------------------
def _fake_clamd(answer: bytes) -> tuple[int, list[bytes]]:
    """A one-shot clamd on localhost that records the INSTREAM payload."""
    server = socket.create_server(("127.0.0.1", 0))
    received: list[bytes] = []

    def serve() -> None:
        conn, _ = server.accept()
        with conn:
            data = b""
            while not data.endswith(struct.pack("!L", 0)):
                part = conn.recv(65536)
                if not part:
                    break
                data += part
            received.append(data)
            conn.sendall(answer)
        server.close()

    threading.Thread(target=serve, daemon=True).start()
    return server.getsockname()[1], received


@pytest.mark.parametrize(
    ("answer", "status"),
    [(b"stream: OK\0", "CLEAN"), (b"stream: Eicar-Test-Signature FOUND\0", "INFECTED")],
)
def test_clamd_verdicts(tmp_path: Path, answer: bytes, status: str) -> None:
    path = tmp_path / "file.pdf"
    path.write_bytes(b"%PDF-1.4 content")
    port, received = _fake_clamd(answer)
    verdict = ClamdScanner("127.0.0.1", port, timeout=5).scan("key", path)
    assert verdict.status == status
    assert received[0].startswith(b"zINSTREAM\0")
    assert b"%PDF-1.4 content" in received[0]


def test_clamd_errors_are_temporary(tmp_path: Path) -> None:
    path = tmp_path / "file.pdf"
    path.write_bytes(b"x")
    port, _ = _fake_clamd(b"INSTREAM size limit exceeded. ERROR\0")
    with pytest.raises(ScanUnavailable):
        ClamdScanner("127.0.0.1", port, timeout=5).scan("key", path)
    closed = socket.create_server(("127.0.0.1", 0))
    unused = closed.getsockname()[1]
    closed.close()
    with pytest.raises(ScanUnavailable):
        ClamdScanner("127.0.0.1", unused, timeout=2).scan("key", path)
