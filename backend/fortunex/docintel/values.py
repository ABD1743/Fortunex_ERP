"""Small, strict parsers shared by the readers (numbers and dates as printed by buyers)."""

from __future__ import annotations

import re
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
