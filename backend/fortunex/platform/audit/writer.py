"""Append entries to audit.audit_log inside the caller's transaction.

Because the insert shares the business transaction, an audit row exists if and only if the
change was committed.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connections

from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.ids import new_id

MASK = "***"


class AuditAction:
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    SOFT_DELETE = "SOFT_DELETE"
    RESTORE = "RESTORE"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    EXPORT = "EXPORT"
    ACCESS_DENIED = "ACCESS_DENIED"


def chain_key_for(company_id: UUID | None, group_id: UUID | None) -> str:
    """One hash chain per company; group-level and system rows get their own chains."""
    if company_id:
        return f"company:{company_id}"
    if group_id:
        return f"group:{group_id}"
    return "system"


def record(
    *,
    action: str,
    entity_type: str,
    entity_id: str,
    changes: dict[str, Any] | None = None,
    company_id: UUID | None = None,
    group_id: UUID | None = None,
    using: str = "default",
) -> UUID:
    ctx = current_context()
    group = group_id or (ctx.group_id if ctx else None)
    entry_id = new_id()
    payload = json.dumps(changes or {}, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True)
    with connections[using].cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO audit.audit_log
                (id, chain_key, group_id, company_id, actor_user_id, channel, action,
                 entity_type, entity_id, changes, correlation_id, ip_address, user_agent)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s::inet, %s)
            """,
            [
                entry_id,
                chain_key_for(company_id, group),
                group,
                company_id,
                ctx.user_id if ctx else None,
                ctx.channel if ctx else "system",
                action,
                entity_type[:120],
                str(entity_id)[:64],
                payload,
                ctx.correlation_id if ctx and ctx.correlation_id else None,
                ctx.ip_address if ctx else None,
                ctx.user_agent if ctx else None,
            ],
        )
    return entry_id
