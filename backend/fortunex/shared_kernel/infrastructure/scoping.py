"""``scoped()``: the one way a list, record, search, export or AI query is limited to the records a
person may see or change (docs/modules/role-and-data-scope.md §6.2).

Row-level security keeps companies apart in the database. Teams, customers and own records are
limited here::

    rows = scoped(Draft.objects.all(), VIEW_DRAFTS)

A model says which columns hold its company, team, customer and owner::

    class Draft(CompanyScopedModel):
        scope_columns = ScopeColumns(owners=("document__created_by_id",))

Each company is judged by itself: a permission counts only in the company it was granted for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.db.models import Model, Q, QuerySet

from fortunex.shared_kernel.application.authorization import RecordScope, record_scope
from fortunex.shared_kernel.application.context import RequestContext, current_context


@dataclass(frozen=True, slots=True)
class ScopeColumns:
    company: str = "company_id"
    team: str | None = "business_team_id"
    customer: str | None = "customer_party_id"
    owners: tuple[str, ...] = ("created_by_id",)

    def through(self, path: str) -> ScopeColumns:
        """The columns of a parent record, seen from its child (``version`` → ``document``)."""
        return ScopeColumns(
            company=self.company,
            team=f"{path}__{self.team}" if self.team else None,
            customer=f"{path}__{self.customer}" if self.customer else None,
            owners=tuple(f"{path}__{o}" for o in self.owners),
        )


def nothing() -> Q:
    return Q(pk__in=())


def _owned(columns: ScopeColumns, user_id: UUID | None) -> Q:
    q = nothing()
    for column in columns.owners:
        q |= Q(**{column: user_id})
    return q


def _records(scope: RecordScope, columns: ScopeColumns, user_id: UUID | None) -> Q:
    q = nothing()
    if columns.team and scope.teams:
        q |= Q(**{f"{columns.team}__in": scope.teams})
    if columns.customer and scope.customers:
        q |= Q(**{f"{columns.customer}__in": scope.customers})
    if scope.own:
        q |= _owned(columns, user_id)
    elif columns.team and scope.own_unassigned:
        q |= Q(**{f"{columns.team}__isnull": True}) & _owned(columns, user_id)
    return q


def scope_columns_of(model: type[Model]) -> ScopeColumns:
    columns = getattr(model, "scope_columns", None)
    if not isinstance(columns, ScopeColumns):
        raise TypeError(f"{model.__name__} does not declare scope_columns")
    return columns


def scope_filter(model: type[Model], permission: str, ctx: RequestContext | None = None) -> Q:
    """The condition behind ``scoped()``, to combine with a module's own exceptions."""
    ctx = ctx or current_context()
    columns = scope_columns_of(model)
    q = nothing()
    if ctx is None:
        return q
    by_scope: dict[RecordScope, list[UUID]] = {}
    for company_id in ctx.company_ids:
        scope = record_scope(ctx, permission, company_id=company_id)
        if not scope.is_empty:
            by_scope.setdefault(scope, []).append(company_id)
    for scope, companies in by_scope.items():
        here = Q(**{f"{columns.company}__in": companies})
        q |= here if scope.everything else here & _records(scope, columns, ctx.user_id)
    return q


def scoped[M: Model](rows: QuerySet[M], permission: str, ctx: RequestContext | None = None) -> QuerySet[M]:
    """Only the rows on which the person holds the permission; none without a role that has it."""
    return rows.filter(scope_filter(rows.model, permission, ctx))


def in_scope(record: Model, permission: str, ctx: RequestContext | None = None) -> bool:
    """The same judgement for one record, whatever company is selected on screen."""
    manager: Any = type(record)._base_manager
    return bool(scoped(manager.filter(pk=record.pk), permission, ctx).exists())
