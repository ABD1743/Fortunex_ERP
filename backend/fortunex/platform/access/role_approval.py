"""Management approves the powerful roles before they count (design §8.2, policy ``USER_ROLE``).

``services.give_role`` sends the request; the engine calls back here, inside the decision's
transaction, when it is decided. The person who receives the role is never an approver of it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from fortunex.platform.access.models import BusinessTeamMember, UserRole
from fortunex.platform.approvals import services as approvals
from fortunex.platform.approvals.domain.rules import BENEFICIARY_ATTRIBUTE, RequestStatus
from fortunex.platform.approvals.registry import register_subject_handler
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import BusinessRuleViolation

if TYPE_CHECKING:
    from fortunex.platform.approvals.models import ApprovalRequest

SUBJECT_TYPE = "access.user_role"
DOC_TYPE = "USER_ROLE"


def _company_to_ask_in(grant: UserRole) -> UUID:
    """A request belongs to one company. A role for all companies is asked for where the
    administrator works; the policy finds Management of the whole group."""
    ctx = current_context()
    allowed = ctx.company_ids if ctx else ()
    if grant.company_id in allowed:
        return grant.company_id
    company = (ctx.active_company_id if ctx else None) or next(iter(allowed), None)
    if company is None:
        raise BusinessRuleViolation("Choose the company you are working in before giving this role.")
    return company


def _in_words(grant: UserRole) -> str:
    teams = BusinessTeamMember.objects.filter(user_id=grant.user_id, valid_to__isnull=True)
    parts = [
        f"{grant.role.name} for {grant.user.display_name}",
        grant.company.legal_name if grant.company else "all companies",
        *sorted(teams.values_list("business_team__name", flat=True)),
        f"until {grant.valid_to:%d %b %Y}" if grant.valid_to else "",
        f"Reason: {grant.reason}",
    ]
    text = " · ".join(p for p in parts if p)
    return text if len(text) <= 300 else text[:299] + "…"


def ask_for_approval(grant: UserRole) -> ApprovalRequest:
    return approvals.submit(
        approvals.SubmitApproval(
            doc_type=DOC_TYPE,
            subject_type=SUBJECT_TYPE,
            subject_id=grant.pk,
            subject_ref=grant.role.code,
            subject_title=_in_words(grant),
            company_id=_company_to_ask_in(grant),
            attributes={"role": grant.role.code, BENEFICIARY_ATTRIBUTE: str(grant.user_id)},
        )
    )


class UserRoleApprovalHandler:
    def on_approval_completed(self, request: ApprovalRequest) -> None:
        from fortunex.platform.access import services

        if request.status == RequestStatus.APPROVED:
            services.activate_grant(request.subject_id)
        else:
            services.close_request(request.subject_id, withdrawn=request.status == RequestStatus.CANCELLED)


_handler = UserRoleApprovalHandler()


def install() -> None:
    register_subject_handler(SUBJECT_TYPE, _handler)
