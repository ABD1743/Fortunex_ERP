"""Master-data matching (AI-native §4.2, ⑤): names in a document → records in the ERP.

Business modules register matchers (masters: buyer party, currency). The platform knows which
payload fields are matched and how; it never creates master data: an unmatched value stays a review
item ("buyer 'Catalyst Creative' not found: choose or create the party").
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock
from typing import Any
from uuid import UUID

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MatchQuery:
    group_id: UUID
    company_id: UUID
    value: str


@dataclass(frozen=True, slots=True)
class MatchResult:
    score: int  # exact 100, fuzzy similarity × 100, none 0
    record_id: str = ""
    code: str = ""
    label: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def as_json(self, kind: str) -> dict[str, Any]:
        return {
            "kind": kind,
            "score": self.score,
            "id": self.record_id,
            "code": self.code,
            "label": self.label,
            "candidates": self.candidates,
        }


Matcher = Callable[[MatchQuery], MatchResult]

#: Which fields of a payload are matched, and by which matcher kind.
MATCH_FIELDS: dict[str, dict[str, str]] = {
    "BUYER_ORDER": {"buyer_name": "party.buyer", "currency": "currency"},
}

_matchers: dict[str, Matcher] = {}
_lock = RLock()


def register_matcher(kind: str, matcher: Matcher) -> None:
    with _lock:
        _matchers[kind] = matcher


def unregister_matcher(kind: str) -> None:
    with _lock:
        _matchers.pop(kind, None)


def match_payload(
    schema_name: str, payload: dict[str, Any], *, group_id: UUID, company_id: UUID
) -> dict[str, Any]:
    """{path: match} for every matched field with a value and a registered matcher."""
    out: dict[str, Any] = {}
    for path, kind in MATCH_FIELDS.get(schema_name, {}).items():
        value = payload.get(path)
        with _lock:
            matcher = _matchers.get(kind)
        if matcher is None or not isinstance(value, str) or not value.strip():
            continue
        try:
            out[path] = matcher(MatchQuery(group_id, company_id, value.strip())).as_json(kind)
        except Exception:
            logger.exception("matcher %s failed", kind)
            out[path] = MatchResult(0).as_json(kind)
    return out
