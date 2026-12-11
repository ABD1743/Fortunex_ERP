"""Approval of new parties (approval engine subject ``masters.party``, policy ``PARTY``).

A party is submitted from ``services.submit_party``; the engine calls back here, inside the
decision's transaction, when the request reaches its outcome.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.utils import timezone

from fortunex.modules.masters.domain.rules import PartyStatus
from fortunex.platform.approvals.domain.rules import RequestStatus
from fortunex.platform.approvals.registry import register_subject_handler
from fortunex.shared_kernel.application.context import current_context

if TYPE_CHECKING:
    from fortunex.platform.approvals.models import ApprovalRequest

SUBJECT_TYPE = "masters.party"
DOC_TYPE = "PARTY"


class PartyApprovalHandler:
    def on_approval_completed(self, request: ApprovalRequest) -> None:
        from fortunex.modules.masters.models import Party

        party = Party.objects.select_for_update().get(pk=request.subject_id)
        if party.status != PartyStatus.PENDING_APPROVAL:
            return  # status changed outside the request (e.g. merged); nothing to apply
        ctx = current_context()
        decider = ctx.user_id if ctx else None
        now = timezone.now()
        if request.status == RequestStatus.APPROVED:
            party.status = PartyStatus.ACTIVE
            party.approved_by_id = decider
            party.approved_at = now
            party.status_reason = ""
            if party.ai_generated and party.ai_reviewed_by_id is None and decider is not None:
                party.ai_reviewed_by_id = decider
                party.ai_reviewed_at = now
        elif request.status == RequestStatus.REJECTED:
            party.status = PartyStatus.REJECTED
            party.status_reason = "Rejected in approval"
        else:  # RETURNED or CANCELLED: back to the requester for changes
            party.status = PartyStatus.DRAFT
            party.status_reason = "Returned for changes" if request.status == RequestStatus.RETURNED else ""
        party.save()


_handler = PartyApprovalHandler()


def install() -> None:
    register_subject_handler(SUBJECT_TYPE, _handler)
