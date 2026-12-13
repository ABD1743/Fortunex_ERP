"""Business Rules Engine (AI-native architecture §4.4).

A rule is code registered for a subject (a payload schema such as ``BUYER_ORDER``, or a module's
document type such as ``SALE_ORDER``)::

    @rule("BUYER_ORDER", code="ORD-LINE-AMOUNT", severity=Severity.ERROR,
          description="Line amount = pieces × unit price", params={"tolerance": 0.05})
    def line_amount(payload, ctx):
        for line in payload["lines"]:
            if ...:
                yield Finding("…", (f"lines.{line['key']}.amount",))

A rule yields a ``Finding`` for every violation; no finding means it passed. The **same rules run
for human entry** (inside the module service) and for AI drafts (before review), so the reviewer
sees problems before the approver does. Thresholds live in ``core.rule_setting`` per company, so
Management can tune them without a release; a rule marked ``locked`` cannot be switched off there.

This module is framework-free: settings and facts (master-data matches, duplicates) are handed in
through ``RuleContext`` by the caller.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from threading import RLock
from typing import Any
from uuid import UUID

logger = logging.getLogger(__name__)

RULE_CODE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")


class Severity(StrEnum):
    ERROR = "ERROR"  # the record cannot go on (submission and saving are refused)
    WARNING = "WARNING"  # a person must look; it does not block


class Outcome(StrEnum):
    PASS = "PASS"  # noqa: S105 - an outcome, not a password
    WARNING = "WARNING"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class Finding:
    message: str
    paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RuleSettingValue:
    enabled: bool = True
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RuleContext:
    company_id: UUID | None
    group_id: UUID | None
    settings: Mapping[str, RuleSettingValue] = field(default_factory=dict)
    facts: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RuleResult:
    code: str
    outcome: Outcome
    message: str
    paths: tuple[str, ...] = ()
    description: str = ""

    def as_json(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "outcome": self.outcome.value,
            "message": self.message,
            "paths": list(self.paths),
            "description": self.description,
        }


RuleFn = Callable[[Mapping[str, Any], "BoundRule"], Iterable[Finding] | None]


@dataclass(frozen=True, slots=True)
class Rule:
    subject: str
    code: str
    severity: Severity
    description: str
    fn: Callable[..., Iterable[Finding] | None]
    params: Mapping[str, Any] = field(default_factory=dict)
    locked: bool = False


@dataclass(frozen=True, slots=True)
class BoundRule:
    """What a rule function receives besides the payload: its parameters and the context."""

    rule: Rule
    ctx: RuleContext
    params: Mapping[str, Any]

    def param(self, name: str) -> Any:
        return self.params[name]

    def fact(self, name: str, default: Any = None) -> Any:
        return self.ctx.facts.get(name, default)


_rules: dict[str, dict[str, Rule]] = {}
_lock = RLock()


def register(r: Rule) -> Rule:
    if not RULE_CODE.match(r.code):
        raise ValueError(f"Rule code {r.code!r} must look like ORD-LINE-AMOUNT")
    with _lock:
        existing = _rules.setdefault(r.subject, {}).get(r.code)
        if existing is not None and existing.fn is not r.fn:
            raise ValueError(f"Rule {r.code} is already registered for {r.subject}")
        _rules[r.subject][r.code] = r
    return r


def rule(
    subject: str,
    *,
    code: str,
    severity: Severity,
    description: str,
    params: Mapping[str, Any] | None = None,
    locked: bool = False,
) -> Callable[[Callable[..., Iterable[Finding] | None]], Callable[..., Iterable[Finding] | None]]:
    def wrap(fn: Callable[..., Iterable[Finding] | None]) -> Callable[..., Iterable[Finding] | None]:
        register(Rule(subject, code, severity, description, fn, dict(params or {}), locked))
        return fn

    return wrap


def rules_for(subject: str) -> list[Rule]:
    with _lock:
        return sorted(_rules.get(subject, {}).values(), key=lambda r: r.code)


def all_rules() -> list[Rule]:
    with _lock:
        return sorted(
            (r for by_code in _rules.values() for r in by_code.values()), key=lambda r: (r.subject, r.code)
        )


def find(code: str) -> Rule | None:
    with _lock:
        return next((by_code[code] for by_code in _rules.values() if code in by_code), None)


def evaluate(subject: str, payload: Mapping[str, Any], ctx: RuleContext) -> list[RuleResult]:
    """Run every enabled rule of ``subject``. A rule that crashes is reported as an error result
    (never silently passed): data it cannot judge must be looked at by a person."""
    results: list[RuleResult] = []
    for r in rules_for(subject):
        setting = ctx.settings.get(r.code)
        if setting is not None and not setting.enabled and not r.locked:
            continue
        params = {**r.params, **(dict(setting.params) if setting else {})}
        bound = BoundRule(r, ctx, params)
        try:
            findings = list(r.fn(payload, bound) or ())
        except Exception as exc:
            logger.exception("rule %s crashed", r.code)
            results.append(
                RuleResult(
                    r.code,
                    Outcome.ERROR,
                    f"The rule could not be checked ({type(exc).__name__}).",
                    (),
                    r.description,
                )
            )
            continue
        if not findings:
            results.append(RuleResult(r.code, Outcome.PASS, "", (), r.description))
            continue
        outcome = Outcome.ERROR if r.severity is Severity.ERROR else Outcome.WARNING
        results.extend(RuleResult(r.code, outcome, f.message, f.paths, r.description) for f in findings)
    return results


def blocking(results: Iterable[RuleResult]) -> bool:
    return any(r.outcome is Outcome.ERROR for r in results)


def clean_params(r: Rule, params: Any) -> dict[str, Any]:
    """Parameters a person may set: only the rule's own names, with the type of the default."""
    if not isinstance(params, Mapping):
        raise ValueError("Parameters must be an object.")
    out: dict[str, Any] = {}
    for name, value in params.items():
        if name not in r.params:
            raise ValueError(f"Unknown parameter {name!r} for {r.code}.")
        default = r.params[name]
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError(f"{name} must be true or false.")
        elif isinstance(default, int | float):
            if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
                raise ValueError(f"{name} must be a number of at least 0.")
            value = float(value) if isinstance(default, float) else int(value)
        elif isinstance(default, str) and (not isinstance(value, str) or len(value) > 100):
            raise ValueError(f"{name} must be text of at most 100 characters.")
        out[name] = value
    return out
