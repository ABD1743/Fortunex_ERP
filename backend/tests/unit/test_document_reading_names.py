"""The processing worker saves a stored file as plain ``content``: readers must go by what is in the
file, never by its name."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from fortunex.platform.documents.domain.rules import FileKind
from fortunex.platform.documents.reading.readers import UnreadableFile, read_file


def test_a_workbook_is_read_without_its_extension(tmp_path: Path):
    wb = Workbook()
    wb.active.append(["Style", 100])
    wb.save(tmp_path / "x.xlsx")
    path = (tmp_path / "x.xlsx").rename(tmp_path / "content")
    assert [s.rows for s in read_file(path, FileKind.XLSX).sheets] == [[["Style", "100"]]]


def test_a_word_document_is_read_without_its_extension(tmp_path: Path):
    import docx

    document = docx.Document()
    document.add_paragraph("Style FX-100")
    document.save(str(tmp_path / "x.docx"))
    path = (tmp_path / "x.docx").rename(tmp_path / "content")
    assert "Style FX-100" in read_file(path, FileKind.DOCX).pages[0].text


def test_a_phone_photo_goes_to_ocr_without_its_extension(tmp_path: Path):
    path = tmp_path / "content"
    path.write_bytes(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 32)
    assert read_file(path, FileKind.IMAGE).ocr_pages == [1]
    path.write_bytes(b"not an image at all")
    with pytest.raises(UnreadableFile):
        read_file(path, FileKind.IMAGE)
