"""Small, strict parsers shared by the readers (numbers and dates as printed by buyers)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime

#: Country names as buyers print them → ISO 3166 alpha-2.
COUNTRY = {
    "USA": "US", "UNITED STATES": "US", "US": "US", "PERU": "PE", "CHILE": "CL", "COLOMBIA": "CO",
    "MEXICO": "MX", "CANADA": "CA", "UK": "GB", "UNITED KINGDOM": "GB", "BANGLADESH": "BD", "INDIA": "IN",
    "UAE": "AE", "DUBAI": "AE", "GERMANY": "DE", "SPAIN": "ES", "FRANCE": "FR", "ITALY": "IT",
}  # fmt: skip

_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def number(text: object) -> float | None:
    """``"1,234.50"`` → 1234.5; ``"$12"`` → 12.0; anything else → None."""
    if text is None:
        return None
    if isinstance(text, int | float) and not isinstance(text, bool):
        return float(text)
    cleaned = str(text).replace(",", "").replace("$", "").strip()
    return float(cleaned) if _NUMBER.match(cleaned) else None


def parse_date(text: object, formats: tuple[str, ...]) -> date | None:
    if isinstance(text, datetime):
        return text.date()
    if isinstance(text, date):
        return text
    value = str(text or "").strip()
    if not value:
        return None
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date()  # noqa: DTZ007 - a calendar date, no time zone
        except ValueError:
            continue
    return None


def key(text: object) -> str:
    """Header key: upper case without spaces, underscores, dashes, dots or slashes."""
    return re.sub(r"[\s_\-./]+", "", str(text or "").upper())


_CARTON_NUMBER = re.compile(r"(?:CTNS?|CARTONS?|C)(?:NOS?|NUMBERS?|#)")
_NET_WEIGHT = re.compile(r"(?:TOTAL|TTL)?(?:NET|N)(?:W|WT|WHT|WGT|WEIGHT)(?:\(.*)?")
_GROSS_WEIGHT = re.compile(r"(?:TOTAL|TTL)?(?:GROSS|GRS|G)(?:W|WT|WHT|WGT|WEIGHT)(?:\(.*)?")


def is_packing_header(cells: Iterable[object]) -> bool:
    """The header row of a packing list: it numbers the cartons, or weighs them net and gross. It names
    styles, colours and an "order qty" like an order does, but lists what was packed, not ordered."""
    keys = [key(c) for c in cells]
    if any(_CARTON_NUMBER.fullmatch(k) for k in keys):
        return True
    return any(_NET_WEIGHT.fullmatch(k) for k in keys) and any(_GROSS_WEIGHT.fullmatch(k) for k in keys)


def is_proforma_title(cell: object) -> bool:
    """A cell that titles the document a proforma. "Proforma Invoice No. & Date:" is only a reference
    to one (a factory's commercial invoice names the proforma it was shipped against)."""
    return re.fullmatch(r"(?:THIS|A)?PROFORMA(?:INVOICE)?:?", key(cell)) is not None


def is_commercial_invoice(text: str) -> bool:
    """The running text is titled COMMERCIAL INVOICE (any proforma it names comes after the title)."""
    upper = text.upper()
    title, proforma = upper.find("COMMERCIAL INVOICE"), upper.find("PROFORMA")
    return title >= 0 and (proforma < 0 or title < proforma)
