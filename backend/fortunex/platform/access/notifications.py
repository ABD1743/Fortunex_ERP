"""Notifications of the access module."""

from __future__ import annotations

from fortunex.platform.access.domain.standard import SYSTEM_ADMIN
from fortunex.platform.access.models import Delegation
from fortunex.platform.access.selectors import grants_in_force
from fortunex.platform.approvals.events import ApprovalUnattended
from fortunex.platform.notifications.domain.rules import Category
from fortunex.platform.notifications.services import Message, notify
from fortunex.platform.notifications.types import NotificationType, register_type
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.application.events import subscribe

EMERGENCY_GRANT = "access.emergency_grant"
STAND_IN = "access.stand_in"
NO_APPROVER = "access.no_approver"
STAND_IN_PAGE = "/approvals/stand-in"

TYPES = (
    NotificationType(
        EMERGENCY_GRANT,
        Category.SYSTEM,
        "Role given or ended in an emergency",
        "Someone with database access changed a role outside the normal approval.",
        email_default=True,
        email_mandatory=True,
    ),
    NotificationType(
        STAND_IN,
        Category.APPROVAL,
        "Standing in for an approver",
        "Someone stands in for you, you stand in for someone, or it ended.",
        email_default=True,
    ),
    NotificationType(
        NO_APPROVER,
        Category.SYSTEM,
        "Approval without an approver",
        "A document waits for approval and nobody holds the role that decides it.",
        email_default=True,
        email_mandatory=True,
    ),
)


def tell_about_stand_in(row: Delegation, *, ended: bool) -> None:
    """Both people hear about it, except the one who did it."""
    ctx = current_context()
    actor = ctx.user_id if ctx else None
    approver, stand_in = row.delegator.display_name, row.delegate.display_name
    what = " ".join(
        [
            f"approvals as {row.role.name}" if row.role else "approvals",
            f"for {row.company.legal_name}" if row.company else "for all companies",
        ]
    )
    days = f"{row.starts_on:%d %b %Y} to {row.ends_on:%d %b %Y}"
    if ended:
        title = f"{stand_in} no longer stands in for {approver}"
        body = f"The handover of {what} ({days}) was ended. Reason: {row.revoke_reason}"
    else:
        title = f"{stand_in} stands in for {approver}"
        body = f"{days}: {stand_in} can decide {approver}'s {what}. Reason: {row.reason}"
    notify(
        Message(
            type_code=STAND_IN,
            recipient_ids=tuple({row.delegator_id, row.delegate_id} - {actor}),
            title=title,
            body=body,
            link=STAND_IN_PAGE,
            dedupe_key=f"delegation:{row.pk}:{'ended' if ended else 'created'}",
            subject_type="adm.delegation",
            subject_id=row.pk,
        )
    )


def on_unattended(event: ApprovalUnattended) -> None:
    """Administrators cannot see the document, but they can give the missing role or team."""
    group_id = Company.objects.values_list("group_id", flat=True).get(pk=event.company_id)
    roles = ", ".join(event.roles) or "a named person"
    notify(
        Message(
            type_code=NO_APPROVER,
            recipient_ids=tuple(grants_in_force(group_id, SYSTEM_ADMIN).values_list("user_id", flat=True)),
            title=f"Nobody can approve {event.subject_ref}",
            body=(
                f"{event.step_name} waits for {roles}, and nobody who holds it can decide this request. "
                "Check the roles, the team members and the companies of the approvers."
            ),
            link="/notifications",
            dedupe_key=f"approval-step:{event.step_id}:unattended",
            subject_type="core.approval_request",
            subject_id=event.request_id,
        )
    )


def install() -> None:
    for kind in TYPES:
        register_type(kind)
    subscribe(ApprovalUnattended, on_unattended)
