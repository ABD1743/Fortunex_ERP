"""Automation policy and company AI settings (AI-native §7): kill switch, budget, level, thresholds."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from django.db import transaction

from fortunex.platform.ai.domain.rules import DEFAULT_AMBER, DEFAULT_GREEN, AutonomyLevel
from fortunex.platform.ai.models import AutomationPolicy, CompanySetting
from fortunex.platform.audit import writer as audit
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, ConcurrencyConflict, ValidationFailed

DOC_TYPE = re.compile(r"^[A-Z][A-Z0-9_]{1,39}$")


@dataclass(frozen=True, slots=True)
class Thresholds:
    level: AutonomyLevel
    green: int
    amber: int


def thresholds(company_id: UUID, doc_type: str) -> Thresholds:
    row = AutomationPolicy.objects.filter(company_id=company_id, doc_type=doc_type).first()
    if row is None:
        return Thresholds(AutonomyLevel.L2, DEFAULT_GREEN, DEFAULT_AMBER)
    return Thresholds(AutonomyLevel(row.level), row.green_threshold, row.amber_threshold)


def automation_on(company_id: UUID, doc_type: str) -> bool:
    """False when the company's kill switch is off or the type is at L0."""
    setting = (
        CompanySetting.objects.filter(company_id=company_id).values_list("ai_enabled", flat=True).first()
    )
    if setting is False:
        return False
    return thresholds(company_id, doc_type).level is not AutonomyLevel.L0


def _active_company() -> UUID:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    if ctx.active_company_id is None:
        raise ValidationFailed(details={"company": ["Choose the company you are working in."]})
    return ctx.active_company_id


def company_setting() -> CompanySetting:
    company_id = _active_company()
    row = CompanySetting.objects.filter(company_id=company_id).first()
    return row or CompanySetting(company_id=company_id, ai_enabled=True, monthly_budget_usd=None)


@transaction.atomic
def update_company_setting(
    *, row_version: int | None, ai_enabled: bool, monthly_budget_usd: Any
) -> CompanySetting:
    company_id = _active_company()
    budget: Decimal | None = None
    if monthly_budget_usd not in (None, ""):
        try:
            budget = Decimal(str(monthly_budget_usd)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError) as exc:
            raise ValidationFailed(details={"monthly_budget_usd": ["Enter an amount in USD."]}) from exc
        if budget < 0 or budget > Decimal("99999999.99"):
            raise ValidationFailed(
                details={"monthly_budget_usd": ["Enter an amount from 0 to 99,999,999.99."]}
            )
    row = CompanySetting.objects.select_for_update().filter(company_id=company_id).first()
    if row is None:
        row = CompanySetting(company_id=company_id)
    elif row_version is not None and row.row_version != row_version:
        raise ConcurrencyConflict()
    before = {"ai_enabled": row.ai_enabled, "monthly_budget_usd": str(row.monthly_budget_usd)}
    row.ai_enabled, row.monthly_budget_usd = bool(ai_enabled), budget
    row.save()
    audit.record(
        action="AI_SETTING_CHANGED",
        entity_type="ai.company_setting",
        entity_id=str(row.pk),
        changes={
            "before": before,
            "after": {"ai_enabled": row.ai_enabled, "monthly_budget_usd": str(budget)},
        },
        company_id=company_id,
    )
    return row


def policy_rows() -> list[AutomationPolicy]:
    return list(AutomationPolicy.objects.filter(company_id=_active_company()).order_by("doc_type"))


@transaction.atomic
def set_policy(*, doc_type: str, level: str, green: int, amber: int, note: str = "") -> AutomationPolicy:
    company_id = _active_company()
    errors: dict[str, list[str]] = {}
    if level not in {lv.value for lv in AutonomyLevel}:
        errors["level"] = ["Choose L0 (off) or L2 (draft for review). AI never posts by itself."]
    if not DOC_TYPE.match(doc_type or ""):
        errors["doc_type"] = ["Use a document type code such as BUYER_PO."]
    if not (1 <= amber < green <= 100):
        errors["green_threshold"] = ["Use 1 ≤ amber < green ≤ 100."]
    if errors:
        raise ValidationFailed(details=errors)
    row = (
        AutomationPolicy.objects.select_for_update().filter(company_id=company_id, doc_type=doc_type).first()
    )
    if row is None:
        row = AutomationPolicy(company_id=company_id, doc_type=doc_type)
    before = {"level": row.level, "green": row.green_threshold, "amber": row.amber_threshold}
    row.level, row.green_threshold, row.amber_threshold = level, green, amber
    row.note = " ".join((note or "").split())[:300]
    row.save()
    audit.record(
        action="AI_POLICY_CHANGED",
        entity_type="ai.automation_policy",
        entity_id=str(row.pk),
        changes={
            "doc_type": doc_type,
            "before": before,
            "after": {"level": level, "green": green, "amber": amber},
        },
        company_id=company_id,
    )
    return row
