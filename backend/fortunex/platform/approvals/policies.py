"""Maintain approval policies (administration; the SOP seed uses the same path).

Running requests carry a copy of their steps, so a policy can be changed at any time: the change
applies to documents submitted afterwards.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction

from fortunex.platform.approvals.domain.rules import (
    DOC_TYPE_CODE,
    MAX_BUSINESS_DAYS,
    MAX_STEPS,
    ROLE_CODE,
    ApproverScope,
    ApproverType,
    condition_errors,
)
from fortunex.platform.approvals.models import ApprovalPolicy, ApprovalPolicyStep
from fortunex.platform.identity.models import User
from fortunex.platform.tenancy.models import Location
from fortunex.shared_kernel.domain.errors import ConcurrencyConflict, ValidationFailed


@dataclass(frozen=True, slots=True)
class StepSpec:
    step_no: int
    name: str
    approver_type: str
    approver_roles: Sequence[str] = ()
    approver_scope: str = ApproverScope.COMPANY.value
    approver_user_id: UUID | None = None
    due_business_days: int = 0
    escalate_to_roles: Sequence[str] = ()
    escalate_to_user_id: UUID | None = None
    escalate_scope: str = ApproverScope.COMPANY.value
    escalate_after_business_days: int = 1


@dataclass(frozen=True, slots=True)
class PolicySpec:
    code: str
    name: str
    doc_type: str
    steps: Sequence[StepSpec]
    condition: Mapping[str, Any] = field(default_factory=dict)
    priority: int = 0
    calendar_location_id: UUID | None = None
    require_distinct_approvers: bool = True
    description: str = ""
    is_active: bool = True


def _step_errors(group_id: UUID, step: StepSpec, prefix: str) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}

    def add(name: str, message: str) -> None:
        errors.setdefault(f"{prefix}.{name}", []).append(message)

    if not step.name.strip() or len(step.name) > 120:
        add("name", "Give the step a name of at most 120 characters.")
    if step.approver_type not in {t.value for t in ApproverType}:
        add("approver_type", "Use ROLE or USER.")
    scopes = {s.value for s in ApproverScope}
    if step.approver_scope not in scopes:
        add("approver_scope", "Use BUSINESS_TEAM, COMPANY or GROUP.")
    if step.escalate_scope not in scopes:
        add("escalate_scope", "Use BUSINESS_TEAM, COMPANY or GROUP.")
    for role in [*step.approver_roles, *step.escalate_to_roles]:
        if not ROLE_CODE.match(role):
            add("roles", f"Invalid role code {role!r}.")
    if step.approver_type == ApproverType.ROLE.value:
        if not step.approver_roles:
            add("approver_roles", "Name at least one role.")
        if step.approver_user_id:
            add("approver_user_id", "Leave empty for a role step.")
    if step.approver_type == ApproverType.USER.value:
        if not step.approver_user_id:
            add("approver_user_id", "Choose the approver.")
        if step.approver_roles:
            add("approver_roles", "Leave empty for a named-user step.")
    for name, value in (
        ("due_business_days", step.due_business_days),
        ("escalate_after_business_days", step.escalate_after_business_days),
    ):
        if not 0 <= value <= MAX_BUSINESS_DAYS:
            add(name, f"Between 0 and {MAX_BUSINESS_DAYS} business days.")
    for name, user_id in (
        ("approver_user_id", step.approver_user_id),
        ("escalate_to_user_id", step.escalate_to_user_id),
    ):
        if user_id and not User.objects.filter(pk=user_id, group_id=group_id, is_active=True).exists():
            add(name, "Not an active user of this group.")
    return errors


def validate(group_id: UUID, spec: PolicySpec) -> None:
    errors: dict[str, list[str]] = {}
    if not DOC_TYPE_CODE.match(spec.code or ""):
        errors["code"] = ["Use an upper-case code such as SALE_ORDER."]
    if not DOC_TYPE_CODE.match(spec.doc_type or ""):
        errors["doc_type"] = ["Use an upper-case document type such as SALE_ORDER."]
    if not spec.name.strip() or len(spec.name) > 200:
        errors["name"] = ["Give the policy a name of at most 200 characters."]
    if not -1000 <= spec.priority <= 1000:
        errors["priority"] = ["Between -1000 and 1000."]
    problems = condition_errors(spec.condition)
    if problems:
        errors["condition"] = problems
    if (
        spec.calendar_location_id
        and not Location.objects.filter(pk=spec.calendar_location_id, company__group_id=group_id).exists()
    ):
        errors["calendar_location_id"] = ["Unknown office."]
    numbers = [s.step_no for s in spec.steps]
    if not spec.steps:
        errors["steps"] = ["A policy needs at least one step."]
    elif len(spec.steps) > MAX_STEPS:
        errors["steps"] = [f"At most {MAX_STEPS} steps."]
    elif sorted(numbers) != list(range(1, len(numbers) + 1)):
        errors["steps"] = ["Number the steps 1, 2, 3 … without gaps."]
    for index, step in enumerate(spec.steps):
        errors.update(_step_errors(group_id, step, f"steps[{index}]"))
    if errors:
        raise ValidationFailed(details=errors)


def _write_steps(policy: ApprovalPolicy, steps: Sequence[StepSpec]) -> None:
    for old in policy.steps.all():  # deleted one by one so every removal is audited
        old.delete()
    for s in sorted(steps, key=lambda x: x.step_no):
        ApprovalPolicyStep.objects.create(
            group_id=policy.group_id,
            policy=policy,
            step_no=s.step_no,
            name=s.name.strip(),
            approver_type=s.approver_type,
            approver_roles=list(s.approver_roles),
            approver_scope=s.approver_scope,
            approver_user_id=s.approver_user_id,
            due_business_days=s.due_business_days,
            escalate_to_roles=list(s.escalate_to_roles),
            escalate_to_user_id=s.escalate_to_user_id,
            escalate_scope=s.escalate_scope,
            escalate_after_business_days=s.escalate_after_business_days,
        )


def _apply(policy: ApprovalPolicy, spec: PolicySpec) -> None:
    policy.code = spec.code
    policy.name = spec.name.strip()
    policy.doc_type = spec.doc_type
    policy.condition = dict(spec.condition)
    policy.priority = spec.priority
    policy.calendar_location_id = spec.calendar_location_id
    policy.require_distinct_approvers = spec.require_distinct_approvers
    policy.description = spec.description.strip()
    policy.is_active = spec.is_active


def _save(policy: ApprovalPolicy) -> None:
    try:
        with transaction.atomic():
            policy.save()
    except IntegrityError as exc:
        raise ValidationFailed(
            details={
                "code": ["The code must be unique."],
                "priority": ["Another active policy for this document type has the same priority."],
            }
        ) from exc


def create_policy(group_id: UUID, spec: PolicySpec) -> ApprovalPolicy:
    validate(group_id, spec)
    with transaction.atomic():
        policy = ApprovalPolicy(group_id=group_id)
        _apply(policy, spec)
        _save(policy)
        _write_steps(policy, spec.steps)
    return policy


def update_policy(policy: ApprovalPolicy, spec: PolicySpec, *, expected_version: int) -> ApprovalPolicy:
    validate(policy.group_id, spec)
    with transaction.atomic():
        if policy.row_version != expected_version:
            raise ConcurrencyConflict()
        _apply(policy, spec)
        _save(policy)
        _write_steps(policy, spec.steps)
    return policy
