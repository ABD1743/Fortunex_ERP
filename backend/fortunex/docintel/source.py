"""What a reader works on: the text intake already read, and the file for layout readers.

Intake (Attachment & Document Intake) reads every file once and stores its page texts and cell
grids. Readers that only need text (the Wal-Mart .rtf reader, order sheets) work on those, so the
AI worker never opens untrusted files again. Readers that need more than that (word positions in a
PDF, typed cells and formulas of a workbook) also get ``path``, a private temporary
copy of the scanned-clean file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

#: File kinds, as intake names them.
TEXT_KINDS = frozenset({"PDF", "DOCX", "DOC", "RTF", "IMAGE", "EML", "MSG"})
GRID_KINDS = frozenset({"XLSX", "XLS", "CSV"})


@dataclass(frozen=True, slots=True)
class Grid:
    """One sheet (or one table of a document): rows of cell texts."""

    name: str
    rows: list[list[str]]


@dataclass(frozen=True, slots=True)
class SourceDocument:
    name: str
    kind: str  # PDF, XLSX, XLS, CSV, DOCX, RTF, IMAGE …
    pages: tuple[str, ...] = ()
    sheets: tuple[Grid, ...] = field(default_factory=tuple)
    path: Path | None = None  # the file itself, for readers that need the layout

    @property
    def is_grid(self) -> bool:
        return self.kind in GRID_KINDS

    def head(self, pages: int = 2, chars: int = 6000) -> str:
        """Text of the first pages, for recognition."""
        return "\n".join(self.pages[:pages])[:chars]

    def text(self, limit: int = 60_000) -> str:
        """All text in reading order; sheets as ``a | b | c`` lines."""
        parts = list(self.pages)
        for sheet in self.sheets:
            parts.append(f"## Sheet {sheet.name}")
            parts.extend(" | ".join(c for c in row if c) for row in sheet.rows)
        return "\n".join(p for p in parts if p)[:limit]
