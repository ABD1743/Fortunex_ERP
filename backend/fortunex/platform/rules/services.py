"""Reading and changing rule settings (``rules.manage_settings``)."""

from __future__ import annotations

from uuid import UUID

from django.db import transaction

from fortunex.platform.rules import engine
from fortunex.platform.rules.engine import RuleSettingValue
from fortunex.platform.rules.models import RuleSetting
from fortunex.shared_kernel.domain.errors import NotFound, ValidationFailed


def settings_for(company_id: UUID) -> dict[str, RuleSettingValue]:
    return {
        s.rule_code: RuleSettingValue(s.enabled, dict(s.params))
        for s in RuleSetting.objects.filter(company_id=company_id)
    }


@transaction.atomic
def set_rule_setting(
    company_id: UUID, rule_code: str, *, enabled: bool, params: object, note: str = ""
) -> RuleSetting:
    r = engine.find(rule_code)
    if r is None:
        raise NotFound(f"There is no rule {rule_code}.")
    if not enabled and r.locked:
        raise ValidationFailed(details={"enabled": [f"{rule_code} cannot be switched off."]})
    try:
        clean = engine.clean_params(r, params or {})
    except ValueError as exc:
        raise ValidationFailed(details={"params": [str(exc)]}) from exc
    setting = (
        RuleSetting.objects.select_for_update().filter(company_id=company_id, rule_code=rule_code).first()
    )
    if setting is None:
        setting = RuleSetting(company_id=company_id, rule_code=rule_code)
    setting.enabled, setting.params, setting.note = enabled, clean, (note or "").strip()[:300]
    setting.save()
    return setting
