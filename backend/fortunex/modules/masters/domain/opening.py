"""The opening master data workbook: what each sheet may hold, read without Django.

Sheets (each optional, first row = headings): Parties, Addresses, Contacts, Seasons, Teams. The values
themselves are checked by the services that store them; this module finds rows and columns only.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

#: Sheet → (headings it must have, headings it may have).
SHEETS: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "Parties": (
        ("code", "name", "roles", "country", "status"),
        ("scope", "currency", "owner", "companies", "related", "note"),
    ),
    "Addresses": (
        ("party", "type", "line 1", "city", "country"),
        ("label", "line 2", "state", "postal code"),
    ),
    "Contacts": (("party", "name"), ("email", "phone", "primary")),
    "Seasons": (("code", "name", "type", "year"), ("buyer",)),
    "Teams": (("team", "buyer"), ("note",)),
}
PARTY_STATUSES = frozenset({"ACTIVE", "DRAFT"})


class WorkbookUnreadable(ValueError):
    """The workbook does not have the agreed layout."""


@dataclass(frozen=True, slots=True)
class Row:
    sheet: str
    number: int  # as Excel shows it
    values: Mapping[str, str]

    def __getitem__(self, name: str) -> str:
        return self.values.get(name, "")

    def yes(self, name: str) -> bool:
        return self[name].upper() in {"YES", "Y", "TRUE", "1"}

    def many(self, name: str) -> list[str]:
        return [part.strip().upper() for part in self[name].split(",") if part.strip()]

    def whole(self, name: str) -> int:
        try:
            return int(self[name])
        except ValueError:
            raise WorkbookUnreadable(f"{self.where}: '{name}' must be a whole number.") from None

    @property
    def where(self) -> str:
        return f"{self.sheet} row {self.number}"


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def read_sheet(title: str, rows: Iterable[Sequence[object]]) -> Iterator[Row]:
    """The filled rows of a known sheet. A missing or unknown heading is refused, never guessed."""
    needed, optional = SHEETS[title]
    lines = iter(rows)
    headings = [_text(v).lower() for v in next(lines, ())]
    missing = [h for h in needed if h not in headings]
    unknown = [h for h in headings if h and h not in needed + optional]
    if missing or unknown:
        raise WorkbookUnreadable(
            f"{title}: missing column(s) {', '.join(missing) or '-'}, unknown column(s) "
            f"{', '.join(unknown) or '-'}."
        )
    for number, line in enumerate(lines, start=2):
        values = {h: _text(v) for h, v in zip(headings, line, strict=False) if h}
        if any(values.values()):
            yield Row(title, number, values)
