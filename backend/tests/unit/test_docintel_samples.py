"""The ported readers on the ERP Automation Hub's real buyer files, compared with the Hub's own
expected results. The files are buyer documents and stay out of this repository: point
``DOCINTEL_SAMPLES`` at the Hub's ``tests/samples`` folder (``expected.json`` sits beside it) to
run these tests; without it they are skipped.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fortunex.docintel import Grid, SourceDocument, read, recognise
from fortunex.platform.documents.domain.rules import FileKind
from fortunex.platform.documents.reading.readers import read_file

SAMPLES = Path(os.environ.get("DOCINTEL_SAMPLES", ""))
KINDS = {".pdf": "PDF", ".xlsx": "XLSX", ".xlsm": "XLSX", ".xls": "XLS", ".csv": "CSV", ".rtf": "RTF"}

pytestmark = pytest.mark.skipif(
    not os.environ.get("DOCINTEL_SAMPLES") or not (SAMPLES / "../expected.json").is_file(),
    reason="DOCINTEL_SAMPLES is not set to the Hub's tests/samples folder",
)


def _expected() -> dict[str, dict]:
    return json.loads((SAMPLES / "../expected.json").read_text(encoding="utf-8"))


def _orders(case: dict) -> list[dict]:
    """The Hub's buyer orders it read as READY (other routes are other documents)."""
    return [
        i for i in case.get("items", []) if i.get("route") == "wf_po_order" and i.get("status") == "READY"
    ]


def _cases() -> list[Path]:
    if not os.environ.get("DOCINTEL_SAMPLES") or not SAMPLES.is_dir():
        return []
    expected = _expected() if (SAMPLES / "../expected.json").is_file() else {}
    return [
        f
        for f in sorted(SAMPLES.iterdir())
        if f.suffix.lower() in KINDS and _orders(expected.get(f.name, {}))
    ]


def _source(path: Path) -> SourceDocument:
    kind = KINDS[path.suffix.lower()]
    result = read_file(path, FileKind(kind))
    return SourceDocument(
        name=path.name,
        kind=kind,
        pages=tuple(p.text for p in result.pages),
        sheets=tuple(Grid(s.name, s.rows) for s in result.sheets),
        path=path,
    )


@pytest.mark.parametrize("path", _cases(), ids=lambda p: p.name)
def test_ready_samples_read_like_the_hub(path: Path):
    expected = _expected()[path.name]
    source = _source(path)
    found = recognise(source) or recognise(source, doc_type="SALES_ORDER_EXCEL")
    if found is None:
        pytest.skip("Its Hub workflow is not ported yet")
    out = read(source, found.reader)
    got = {(o.po_number, o.total_quantity, round(o.total_amount, 2)) for o in out.records}
    want = {(i["ref"], i["pcs"], round(i["amount"], 2)) for i in _orders(expected)}
    assert want <= got
    assert not [c for o in out.records for c in o.checks if c.severity.value == "ERROR"]
