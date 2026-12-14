"""What business modules may use of the access module."""

from __future__ import annotations

from uuid import UUID

from fortunex.platform.access.directory import CustomerSource, set_customer_source
from fortunex.platform.access.models import BusinessTeam

__all__ = ["CustomerSource", "set_customer_source", "team_by_code"]


def team_by_code(group_id: UUID, code: str) -> UUID | None:
    """The active business team with this code."""
    return (
        BusinessTeam.objects.filter(group_id=group_id, code=code, is_active=True)
        .values_list("pk", flat=True)
        .first()
    )
