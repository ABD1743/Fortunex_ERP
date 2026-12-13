"""``core.rule_setting``: per company, a rule switched off or tuned (tolerances, windows)."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from fortunex.shared_kernel.infrastructure.models import CompanyScopedModel, schema_table

RULE_CODE_SQL = r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)+$"


class RuleSetting(CompanyScopedModel):
    rule_code = models.CharField(max_length=40)
    enabled = models.BooleanField(default=True)
    params = models.JSONField(default=dict, blank=True)
    note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "rule_setting")
        ordering = ("rule_code",)
        constraints = [
            models.UniqueConstraint(fields=["company", "rule_code"], name="rule_setting_uq"),
            models.CheckConstraint(condition=Q(rule_code__regex=RULE_CODE_SQL), name="rule_setting_code_chk"),
        ]

    def __str__(self) -> str:
        return self.rule_code
