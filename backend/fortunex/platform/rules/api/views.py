"""Business rules API: the registered rules with the company's settings (``rules.manage_settings``)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.platform.rules import engine, services
from fortunex.platform.rules.api import serializers as s
from fortunex.platform.rules.models import RuleSetting
from fortunex.platform.rules.permissions import MANAGE_SETTINGS
from fortunex.shared_kernel.api.permissions import requires_permission
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, NotFound, ValidationFailed

TAGS = ["rules"]


def _company() -> UUID:
    ctx = current_context()
    if ctx is None or ctx.user_id is None:
        raise AuthenticationRequired()
    if ctx.active_company_id is None:
        raise ValidationFailed(details={"company": ["Choose the company you are working in."]})
    return ctx.active_company_id


def _row(r: engine.Rule, setting: RuleSetting | None) -> dict[str, Any]:
    return {
        "subject": r.subject,
        "code": r.code,
        "severity": r.severity.value,
        "description": r.description,
        "locked": r.locked,
        "default_params": dict(r.params),
        "enabled": setting.enabled if setting else True,
        "params": {**r.params, **(setting.params if setting else {})},
        "note": setting.note if setting else "",
    }


class RuleListView(APIView):
    @extend_schema(tags=TAGS, responses=s.RuleSerializer(many=True))
    def get(self, request: Request) -> Response:
        stored = {x.rule_code: x for x in RuleSetting.objects.filter(company_id=_company())}
        return Response(
            s.RuleSerializer([_row(r, stored.get(r.code)) for r in engine.all_rules()], many=True).data
        )


class RuleSettingView(APIView):
    permission_classes = [requires_permission(MANAGE_SETTINGS)]

    @extend_schema(tags=TAGS, request=s.RuleSettingUpdateSerializer, responses=s.RuleSerializer)
    def put(self, request: Request, code: str) -> Response:
        data = s.RuleSettingUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        setting = services.set_rule_setting(
            _company(), code, enabled=v["enabled"], params=v.get("params", {}), note=v.get("note", "")
        )
        r = engine.find(code)
        if r is None:
            raise NotFound()
        return Response(s.RuleSerializer(_row(r, setting)).data)
