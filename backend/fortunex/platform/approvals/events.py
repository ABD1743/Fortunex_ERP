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


@dataclass(frozen=True, kw_only=True)
class ApprovalStepActivated(ApprovalEvent):
    """A step is waiting for a decision: tell its approvers (in-app + e-mail)."""

    step_id: UUID
    step_no: int
    step_name: str
    approver_ids: tuple[UUID, ...]
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalReminderDue(ApprovalEvent):
    """The step reached its deadline without a decision (SOP rule R41, first half)."""

    step_id: UUID
    step_name: str
    approver_ids: tuple[UUID, ...]
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalEscalated(ApprovalEvent):
    """Still pending the next business day: escalated, normally to Management (R41)."""

    step_id: UUID
    step_name: str
    escalated_to_ids: tuple[UUID, ...]
    original_approver_ids: tuple[UUID, ...]
    due_at: datetime


@dataclass(frozen=True, kw_only=True)
class ApprovalCompleted(ApprovalEvent):
    """The request reached its outcome: tell the requester."""

    status: str
    requested_by_id: UUID
    decided_by_id: UUID | None
    comment: str
