"""Push the request context into the PostgreSQL session so row-level security can use it."""

from __future__ import annotations

from django.db import connections

from fortunex.shared_kernel.application.context import RequestContext


def apply_rls_context(ctx: RequestContext | None, using: str = "default") -> None:
    """Set app.* settings for the current transaction (``set_config(..., is_local => true)``).

    Must run inside ``transaction.atomic()``: local settings disappear at commit/rollback,
    so a pooled connection can never carry one user's scope into another request.
    """
    connection = connections[using]
    if not connection.in_atomic_block:
        raise RuntimeError("apply_rls_context() must be called inside transaction.atomic().")

    group_id = str(ctx.group_id) if ctx and ctx.group_id else ""
    company_ids = "{" + ",".join(str(c) for c in ctx.company_ids) + "}" if ctx else "{}"
    user_id = str(ctx.user_id) if ctx and ctx.user_id else ""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('app.group_id', %s, true),"
            " set_config('app.company_ids', %s, true),"
            " set_config('app.user_id', %s, true)",
            [group_id, company_ids, user_id],
        )
