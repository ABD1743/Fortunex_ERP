"""Events published by the approval engine (subscribed to by the notification framework)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fortunex.shared_kernel.application.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class ApprovalEvent(DomainEvent):
    request_id: UUID
    company_id: UUID
    doc_type: str
    subject_type: str
    subject_id: UUID
    subject_ref: str
    subject_path: str


#: (stand-in, approver they stand in for)
StandIns = tuple[tuple[UUID, UUID], ...]


@dataclass(frozen=True, kw_only=True)
class ApprovalStepActivated(ApprovalEvent):
    """A step is waiting for a decision: tell its approvers (in-app + e-mail)."""

    step_id: UUID
    step_no: int
    step_name: str
    approver_ids: tuple[UUID, ...]  # with the stand-ins
    stand_ins: StandIns = ()
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalApproversAdded(ApprovalEvent):
    """Roles, teams or stand-ins changed while the step waited: these people may now decide it."""

    step_id: UUID
    step_name: str
    approver_ids: tuple[UUID, ...]
    stand_ins: StandIns = ()
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalUnattended(ApprovalEvent):
    """Nobody can decide the step, not even after escalation: an administrator has to act."""

    step_id: UUID
    step_name: str
    roles: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class ApprovalReminderDue(ApprovalEvent):
    """The step reached its deadline without a decision (SOP rule R41, first half)."""

    step_id: UUID
    step_name: str
    approver_ids: tuple[UUID, ...]
    stand_ins: StandIns = ()
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalEscalated(ApprovalEvent):
    """Still pending the next business day: escalated, normally to Management (R41). Also at once,
    without original approvers, when nobody holds the approver's role any more."""

    step_id: UUID
    step_name: str
    escalated_to_ids: tuple[UUID, ...]
    stand_ins: StandIns = ()
    original_approver_ids: tuple[UUID, ...]
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalCompleted(ApprovalEvent):
    """The request reached its outcome: tell the requester."""

    status: str
    requested_by_id: UUID
    decided_by_id: UUID | None
    comment: str
