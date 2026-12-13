"""Document Intelligence Layer: from a stored document version to a ``SourceDocument``.

Intake already scanned the file (only clean versions are processed) and stored its page texts and
cell grids. Readers work on those. A layout reader (word positions in a PDF) also gets a private
temporary copy of the file, deleted when the run ends.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fortunex.docintel import Grid, SourceDocument
from fortunex.platform.documents.domain.rules import ScanStatus, VersionStatus
from fortunex.platform.documents.models import DocumentVersion
from fortunex.platform.documents.pipeline import load_text
from fortunex.platform.documents.storage.base import get_store

READABLE = frozenset({VersionStatus.READY, VersionStatus.NEEDS_REVIEW})


class NotReadable(Exception):
    """The version is not (or no longer) a clean, read file."""


def text_only(version: DocumentVersion) -> SourceDocument:
    stored = version.file
    if version.status not in READABLE or stored.scan_status != ScanStatus.CLEAN:
        raise NotReadable(f"Version {version.pk} is {version.status}, scan {stored.scan_status}.")
    result = load_text(stored)
    return SourceDocument(
        name=version.original_name,
        kind=version.kind,
        pages=tuple(p.text for p in result.pages) if result else (),
        sheets=tuple(Grid(s.name, s.rows) for s in result.sheets) if result else (),
    )


@contextmanager
def with_file(version: DocumentVersion, source: SourceDocument) -> Iterator[SourceDocument]:
    """``source`` plus a temporary copy of the file, removed afterwards."""
    folder = Path(tempfile.mkdtemp(prefix="fx-ai-"))
    try:
        path = folder / f"content{Path(version.original_name).suffix.lower()[:10]}"
        get_store().download_to(version.file.storage_key, path)
        yield SourceDocument(source.name, source.kind, source.pages, source.sheets, path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
