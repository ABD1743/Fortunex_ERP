"""Whose documents a person sees and may change (docs/modules/role-and-data-scope.md §6).

A document is visible when one of these is true:

* it is in the scope of the person's ``documents.view`` (their teams, customers, or everything);
* the person uploaded it;
* it has no team yet, its buyer is served by the team of a Business Head, and that Business Head
  may take it for the team;
* another module lets the person read it, for example because they must decide on its draft;
* it is attached to a record the person may see (single documents only).

Anything else answers "not found": that it exists is not confirmed either.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from threading import RLock
from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet

from fortunex.platform.documents.models import Document
from fortunex.platform.documents.permissions import MANAGE, UPLOAD, VIEW
from fortunex.platform.documents.subjects import can_view_subject
from fortunex.shared_kernel.application.authorization import record_scope
from fortunex.shared_kernel.application.context import RequestContext
from fortunex.shared_kernel.application.teams import team_directory
from fortunex.shared_kernel.infrastructure.scoping import in_scope, nothing, scope_filter

#: Gives the ids (a subquery) of documents the person may read for a reason of the other module.
DocumentReader = Callable[[RequestContext], Any]

_readers: dict[str, DocumentReader] = {}
_lock = RLock()


def register_document_reader(name: str, reader: DocumentReader) -> None:
    with _lock:
        _readers[name] = reader


def claimable_filter(ctx: RequestContext) -> Q:
    """Documents without a team whose buyer is served by a team the person leads."""
    q = nothing()
    for company_id in ctx.company_ids:
        teams = record_scope(ctx, MANAGE, company_id=company_id).teams
        customers = team_directory().customers_of(teams, company_id=company_id) if teams else ()
        if customers:
            q |= Q(company_id=company_id, business_team__isnull=True, customer_party_id__in=customers)
    return q


def visible_documents(ctx: RequestContext) -> QuerySet[Document]:
    q = scope_filter(Document, VIEW, ctx) | Q(created_by_id=ctx.user_id) | claimable_filter(ctx)
    with _lock:
        readers = list(_readers.values())
    for reader in readers:
        q |= Q(pk__in=reader(ctx))
    return Document.objects.filter(q, company_id__in=ctx.company_ids)


def visible_among(ctx: RequestContext, ids: Iterable[UUID]) -> set[UUID]:
    wanted = set(ids)
    return set(visible_documents(ctx).filter(pk__in=wanted).values_list("pk", flat=True)) if wanted else set()


def can_see(ctx: RequestContext, document: Document) -> bool:
    if not ctx.can_access_company(document.company_id):
        return False
    if visible_documents(ctx).filter(pk=document.pk).exists():
        return True
    return document.subject_id is not None and can_view_subject(document.subject_type, document.subject_id)


def can_manage(ctx: RequestContext, document: Document) -> bool:
    return in_scope(document, MANAGE, ctx)


def can_change(ctx: RequestContext, document: Document) -> bool:
    """In the document's own company, whatever company is selected on screen.

    A team corrects its documents together. Roles that see every team (Accounts, Internal Audit,
    Commercial) correct what they uploaded themselves: seeing all documents is no reason to rename
    or archive other people's. ``documents.manage`` is.
    """
    if can_manage(ctx, document):
        return True
    scope = record_scope(ctx, UPLOAD, company_id=document.company_id)
    if scope.everything:
        return document.created_by_id == ctx.user_id
    return in_scope(document, UPLOAD, ctx)


def can_claim(ctx: RequestContext, document: Document) -> bool:
    return Document.objects.filter(claimable_filter(ctx), pk=document.pk).exists()


def may_give_to(ctx: RequestContext, company_id: UUID, team_id: UUID) -> bool:
    """The person works for this team in this company, so they may put records into it."""
    return any(record_scope(ctx, p, company_id=company_id).covers_team(team_id) for p in (UPLOAD, MANAGE))


def works_for_everyone(ctx: RequestContext, company_id: UUID) -> bool:
    return any(record_scope(ctx, p, company_id=company_id).everything for p in (UPLOAD, MANAGE))
