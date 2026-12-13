"""Permissions and approval roles of the demo people, until the Role & Data Scope module exists."""

from __future__ import annotations

from collections.abc import Mapping, Set
from typing import Any
from uuid import UUID

from fortunex.platform.approvals.domain.rules import ApproverScope
from fortunex.platform.identity.models import User
from fortunex.shared_kernel.application.context import RequestContext
from localdemo.people import BY_EMAIL, PEOPLE, may


class DemoPermissionChecker:
    """Grants a demo person's own permissions, in companies they work in. Everyone else is denied."""

    def has_permission(self, ctx: RequestContext, permission: str, *, company_id: UUID | None = None) -> bool:
        if ctx.user_id is None:
            return False
        if company_id is not None and not ctx.can_access_company(company_id):
            return False
        email = User.objects.filter(pk=ctx.user_id, is_active=True).values_list("email", flat=True).first()
        return may(BY_EMAIL.get(email or ""), permission)


class DemoApproverDirectory:
    """Finds the demo people by approval role. The engine itself drops the requester and users
    without access to the company, as it does with the real directory."""

    def users_with_roles(
        self,
        *,
        group_id: UUID,
        company_id: UUID,
        roles: tuple[str, ...],
        scope: ApproverScope,
        attributes: Mapping[str, Any],
    ) -> Set[UUID]:
        emails = [p.email for p in PEOPLE if p.approval_roles & set(roles)]
        return set(
            User.objects.filter(group_id=group_id, email__in=emails, is_active=True).values_list(
                "pk", flat=True
            )
        )
