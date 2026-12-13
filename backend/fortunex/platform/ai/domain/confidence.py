"""Confidence model (AI-native architecture §6).

* field confidence = min(support, master-data match where the field is matched, rule cap);
  a rule or validation error on the field caps it at 0, a warning at 59; a value a person typed
  has support 100 (it still obeys the caps: a corrected value that breaks a rule is not green);
* draft confidence = min(classification, the lowest required-field confidence); a draft with no
  required field present is 0;
* band: ≥ green → GREEN, ≥ amber → AMBER, else RED (thresholds per company and type).

Confidence is not accuracy: accuracy is measured from reviewers' corrections.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from fortunex.docintel.schemas import matches
from fortunex.platform.ai.domain.rules import Band

CAP_ERROR = 0
CAP_WARNING = 59
CAP_NONE = 100


@dataclass(frozen=True, slots=True)
class FieldScore:
    path: str
    support: int
    match: int | None
    rule_cap: int
    required: bool

    @property
    def confidence(self) -> int:
        return min(self.support, CAP_NONE if self.match is None else self.match, self.rule_cap)


def covers(issue_path: str, field_path: str) -> bool:
    """An issue on ``lines.L002`` concerns ``lines.L002.sizes.M``; one on ``""`` concerns no field."""
    return bool(issue_path) and (field_path == issue_path or field_path.startswith(issue_path + "."))


def rule_cap(field_path: str, errors: Iterable[str], warnings: Iterable[str]) -> int:
    if any(covers(p, field_path) for p in errors):
        return CAP_ERROR
    if any(covers(p, field_path) for p in warnings):
        return CAP_WARNING
    return CAP_NONE


def is_required(path: str, patterns: Iterable[str]) -> bool:
    return any(matches(p, path) for p in patterns)


def draft_confidence(classification: float, fields: Iterable[FieldScore]) -> int:
    required = [f.confidence for f in fields if f.required]
    if not required:
        return 0
    return int(min(round(classification), min(required)))


def band(confidence: float, green: int, amber: int) -> Band:
    if confidence >= green:
        return Band.GREEN
    if confidence >= amber:
        return Band.AMBER
    return Band.RED


def counts(fields: Iterable[FieldScore], green: int, amber: int) -> Mapping[str, int]:
    out = {b.value: 0 for b in Band}
    for f in fields:
        out[band(f.confidence, green, amber).value] += 1
    return out
