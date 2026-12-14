"""Approvers of the local demo, until step 3 of Role & Data Scope finds them by role.

What the demo people may see and do already comes from their real roles and teams.
"""

from __future__ import annotations

from collections.abc import Mapping, Set
from typing import Any
from uuid import UUID

from fortunex.platform.approvals.domain.rules import ApproverScope
from fortunex.platform.identity.models import User
from localdemo.people import PEOPLE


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
        emails = [p.email for p in PEOPLE if p.role in roles]
        return set(
            User.objects.filter(group_id=group_id, email__in=emails, is_active=True).values_list(
                "pk", flat=True
            )
        )
