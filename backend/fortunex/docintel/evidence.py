"""Where a value came from, and how well the source supports it.

* ``flatten`` lists the leaf fields of a payload with their paths (``lines.L002.sizes.M``).
* ``Evidence`` searches the source once per value: a page number for documents, a sheet, row and
  column for spreadsheets. The locator is shown beside the field in the review screen.
* ``support`` is the deterministic verifier (AI-native §4.2, §6): a value the model returned that
  appears in the document is supported; one that does not is not, whatever the model's own
  confidence. Fixed-layout readers read by rule, so their values are fully supported and their
  arithmetic is judged by the reader's checks and the rules engine instead.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

from fortunex.docintel.source import SourceDocument

SUPPORT_FIXED = 100
SUPPORT_FOUND = 95
SUPPORT_NOT_FOUND = 40
SUPPORT_EMPTY = 0

_SPACES = re.compile(r"\s+")
_DATE_FORMATS = (
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%m/%d/%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d.%m.%Y",
    "%d-%m-%Y",
    "%d %b %Y",
    "%b %d, %Y",
)


def flatten(payload: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """Leaf fields in document order. Line items use their ``key``; the key itself is not a field."""
    for name, value in payload.items():
        if name == "lines" and isinstance(value, list):
            for line in value:
                if not isinstance(line, dict):
                    continue
                key = str(line.get("key", ""))
                for field, item in line.items():
                    if field == "key":
                        continue
                    if field == "sizes" and isinstance(item, dict):
                        for size, qty in item.items():
                            yield f"lines.{key}.sizes.{size}", qty
                    else:
                        yield f"lines.{key}.{field}", item
        elif not isinstance(value, dict | list):
            yield name, value


def is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number_variants(value: float) -> list[str]:
    whole = float(value).is_integer()
    out = {f"{value:,.0f}", f"{value:.0f}"} if whole else set()
    for places in (2, 3, 4) if not whole else (2,):
        out.add(f"{value:,.{places}f}")
        out.add(f"{value:.{places}f}")
    if not whole:
        text = f"{value}".rstrip("0")
        out.add(text)
        out.add(f"{value:.2f}".replace(".", ","))  # decimal comma: 7,20
        if text.startswith("0."):
            out.add(text[1:])
    return sorted(out, key=len, reverse=True)


def _date_variants(value: str) -> list[str]:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return [value]
    out = {value}
    for fmt in _DATE_FORMATS:
        out.add(day.strftime(fmt).upper())
    out.add(day.strftime("%m/%d/%Y").lstrip("0").replace("/0", "/"))  # 7/4/2026
    return sorted(out, key=len, reverse=True)


@dataclass(frozen=True, slots=True)
class Locator:
    page: int | None = None
    sheet: str | None = None
    row: int | None = None
    col: int | None = None

    def as_json(self) -> dict[str, Any]:
        if self.sheet is not None:
            return {"sheet": self.sheet, "row": self.row, "col": self.col}
        return {"page": self.page}


class Evidence:
    """The source prepared for many look-ups (normalised once)."""

    def __init__(self, source: SourceDocument) -> None:
        self._pages = [_SPACES.sub(" ", p).upper() for p in source.pages]
        self._cells = [
            (sheet.name, r, c, _SPACES.sub(" ", cell).strip().upper())
            for sheet in source.sheets
            for r, row in enumerate(sheet.rows, start=1)
            for c, cell in enumerate(row, start=1)
            if cell
        ]

    def _patterns(self, value: Any) -> list[re.Pattern[str]]:
        if isinstance(value, bool) or is_empty(value):
            return []
        if isinstance(value, int | float):
            texts = _number_variants(float(value))
            return [re.compile(rf"(?<![\d.,]){re.escape(t)}(?![\d])") for t in texts]
        text = _SPACES.sub(" ", str(value)).strip().upper()
        if len(text) < 2:
            return []
        texts = _date_variants(text) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else [text]
        return [re.compile(rf"(?<![A-Z0-9]){re.escape(t)}(?![A-Z0-9])") for t in texts]

    def locate(self, value: Any) -> Locator | None:
        patterns = self._patterns(value)
        if not patterns:
            return None
        for name, row, col, cell in self._cells:
            if any(p.search(cell) for p in patterns):
                return Locator(sheet=name, row=row, col=col)
        for no, page in enumerate(self._pages, start=1):
            if any(p.search(page) for p in patterns):
                return Locator(page=no)
        return None


def support(value: Any, locator: Locator | None, *, fixed_reader: bool) -> int:
    """0–100: how well the source supports ``value``."""
    if is_empty(value):
        return SUPPORT_EMPTY
    if fixed_reader:
        return SUPPORT_FIXED
    return SUPPORT_FOUND if locator is not None else SUPPORT_NOT_FOUND
