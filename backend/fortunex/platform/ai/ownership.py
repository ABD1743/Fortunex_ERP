"""Which team and buyer a draft belongs to (docs/modules/role-and-data-scope.md §6.3).

1. A draft takes the team of its document: the one the uploader chose.
2. Without one, the only team that serves the draft's buyer. Only an **exact** match of the buyer
   counts: a similar name could hand an order to the wrong team.
3. Otherwise none. Where several teams serve the buyer (Walmart USA) the system does not guess.

The document follows its drafts when they agree, so a multi-order file with orders of two teams
stays without a team until a person decides.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import Q

from fortunex.platform.ai.domain.rules import DraftStatus
from fortunex.platform.ai.models import Draft
from fortunex.platform.documents.events import DocumentTeamChanged
from fortunex.platform.documents.models import Document
from fortunex.shared_kernel.application.teams import team_directory
from fortunex.shared_kernel.domain.errors import InvalidStateTransition

BUYER = "party.buyer"
EXACT = 100


def buyer_of(matches: dict[str, Any]) -> UUID | None:
    for match in matches.values():
        if match.get("kind") == BUYER and match.get("score") == EXACT and match.get("id"):
            return UUID(str(match["id"]))
    return None


def settle(draft: Draft, *, group_id: UUID) -> None:
    """Set the draft's buyer from its matches and, while it has no team, its team (not saved)."""
    draft.customer_party_id = buyer_of(draft.matches)
    if draft.business_team_id is not None or draft.customer_party_id is None:
        return
    teams = team_directory().serving(draft.customer_party_id, group_id=group_id, company_id=draft.company_id)
    if len(teams) == 1:
        draft.business_team_id = next(iter(teams))


def settle_document(document_id: UUID) -> None:
    """Give the document the buyer and team its current drafts agree on. A team a person chose is
    never replaced. The document is locked only when something changes."""
    rows = list(
        Draft.objects.filter(document_id=document_id)
        .exclude(status=DraftStatus.SUPERSEDED)
        .values_list("customer_party_id", "business_team_id")
    )
    if not rows:
        return
    buyers, teams = {r[0] for r in rows}, {r[1] for r in rows}
    buyer = next(iter(buyers)) if len(buyers) == 1 else None
    team = next(iter(teams)) if len(teams) == 1 else None
    settled = Q(customer_party_id=buyer) & (Q(business_team__isnull=False) if team else Q())
    if Document.objects.filter(settled, pk=document_id).exists():
        return
    document = Document.objects.select_for_update().get(pk=document_id)
    fields = []
    if document.customer_party_id != buyer:
        document.customer_party_id = buyer
        fields.append("customer_party_id")
    if document.business_team_id is None and team is not None:
        document.business_team_id = team
        fields.append("business_team")
    if fields:
        document.save(update_fields=fields)


def on_team_changed(event: DocumentTeamChanged) -> None:
    """The drafts move with their document, except those a person's approval is waiting on: the
    approvers were chosen for the old team."""
    drafts = Draft.objects.select_for_update().filter(document_id=event.document_id)
    for draft in drafts:
        if draft.business_team_id not in (None, event.old_team_id):
            continue  # an order of another team in the same file
        if draft.status == DraftStatus.PENDING_APPROVAL:
            raise InvalidStateTransition(
                f"{draft.title} is waiting for approval. Withdraw it before you change the team."
            )
        draft.business_team_id = event.new_team_id
        draft.save(update_fields=["business_team"])
