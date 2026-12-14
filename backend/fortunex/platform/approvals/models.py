"""SOP approval engine tables (schema ``core``, database design §7.8).

Policies are group-level configuration. Requests and everything below them belong to the
company of the document being approved and are protected by company row-level security.
Business modules never write these tables: they go through :mod:`.services`.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from fortunex.platform.approvals.domain.rules import (
    MAX_BUSINESS_DAYS,
    ActionType,
    ApproverScope,
    ApproverSource,
    ApproverType,
    RequestStatus,
    StepStatus,
)
from fortunex.shared_kernel.infrastructure.models import (
    CompanyScopedModel,
    GroupScopedModel,
    schema_table,
)

CODE_REGEX = r"^[A-Z][A-Z0-9_]{1,29}$"


def _choices(enum: type) -> list[tuple[str, str]]:
    return [(m.value, m.value.replace("_", " ").capitalize()) for m in enum]  # type: ignore[attr-defined]


def _in(field: str, enum: type) -> Q:
    return Q(**{f"{field}__in": [m.value for m in enum]})  # type: ignore[attr-defined]


# Named choice sets (also used for stable OpenAPI enum names, see SPECTACULAR_SETTINGS).
REQUEST_STATUS_CHOICES = _choices(RequestStatus)
STEP_STATUS_CHOICES = _choices(StepStatus)
APPROVER_SCOPE_CHOICES = _choices(ApproverScope)
APPROVER_TYPE_CHOICES = _choices(ApproverType)
APPROVER_SOURCE_CHOICES = _choices(ApproverSource)
ACTION_TYPE_CHOICES = _choices(ActionType)

_ROLE_ARRAY: dict[str, Any] = {
    "base_field": models.CharField(max_length=30),
    "default": list,
    "blank": True,
    "size": 10,
}


def _step_definition_checks(prefix: str) -> list[models.CheckConstraint]:
    return [
        models.CheckConstraint(condition=_in("approver_type", ApproverType), name=f"{prefix}_type_chk"),
        models.CheckConstraint(
            condition=_in("approver_scope", ApproverScope) & _in("escalate_scope", ApproverScope),
            name=f"{prefix}_scope_chk",
        ),
        models.CheckConstraint(
            condition=(
                Q(approver_type=ApproverType.ROLE.value, approver_user__isnull=True) & ~Q(approver_roles=[])
            )
            | Q(approver_type=ApproverType.USER.value, approver_user__isnull=False, approver_roles=[]),
            name=f"{prefix}_approver_chk",
        ),
        models.CheckConstraint(
            condition=Q(due_business_days__lte=MAX_BUSINESS_DAYS)
            & Q(escalate_after_business_days__lte=MAX_BUSINESS_DAYS),
            name=f"{prefix}_days_chk",
        ),
    ]


class ApprovalPolicy(GroupScopedModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    doc_type = models.CharField(max_length=30)
    condition = models.JSONField(default=dict, blank=True)
    priority = models.SmallIntegerField(default=0)
    calendar_location = models.ForeignKey(
        "tenancy.Location",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="calendar_location_id",
    )
    require_distinct_approvers = models.BooleanField(default=True)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("core", "approval_policy")
        constraints = [
            models.UniqueConstraint("group", "code", name="approval_policy_code_uq"),
            models.UniqueConstraint(
                "group",
                "doc_type",
                "priority",
                condition=Q(is_active=True),
                name="approval_policy_active_priority_uq",
            ),
            models.CheckConstraint(condition=Q(code__regex=CODE_REGEX), name="approval_policy_code_fmt"),
            models.CheckConstraint(
                condition=Q(doc_type__regex=CODE_REGEX), name="approval_policy_doc_type_fmt"
            ),
        ]
        ordering = ["doc_type", "-priority", "code"]

    def __str__(self) -> str:
        return f"{self.code} ({self.doc_type})"


class ApprovalPolicyStep(GroupScopedModel):
    policy = models.ForeignKey(
        ApprovalPolicy, on_delete=models.PROTECT, related_name="steps", db_column="policy_id"
    )
    step_no = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=120)
    approver_type = models.CharField(max_length=10, choices=APPROVER_TYPE_CHOICES)
    approver_roles = ArrayField(**_ROLE_ARRAY)
    approver_scope = models.CharField(
        max_length=15, choices=APPROVER_SCOPE_CHOICES, default=ApproverScope.COMPANY.value
    )
    approver_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="approver_user_id",
    )
    due_business_days = models.PositiveSmallIntegerField(default=0)
    escalate_to_roles = ArrayField(**_ROLE_ARRAY)
    escalate_to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="escalate_to_user_id",
    )
    escalate_scope = models.CharField(
        max_length=15, choices=APPROVER_SCOPE_CHOICES, default=ApproverScope.COMPANY.value
    )
    escalate_after_business_days = models.PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = schema_table("core", "approval_policy_step")
        constraints = [
            models.UniqueConstraint("policy", "step_no", name="approval_policy_step_no_uq"),
            models.CheckConstraint(condition=Q(step_no__gte=1), name="approval_policy_step_no_min"),
            *_step_definition_checks("approval_policy_step"),
        ]
        ordering = ["policy", "step_no"]

    @property
    def has_escalation(self) -> bool:
        return bool(self.escalate_to_roles) or self.escalate_to_user_id is not None


class ApprovalRequest(CompanyScopedModel):
    policy = models.ForeignKey(
        ApprovalPolicy, on_delete=models.PROTECT, related_name="+", db_column="policy_id"
    )
    policy_code = models.CharField(max_length=30)
    doc_type = models.CharField(max_length=30)
    subject_type = models.CharField(max_length=60)
    subject_id = models.UUIDField()
    subject_ref = models.CharField(max_length=60)
    subject_title = models.CharField(max_length=300, blank=True, default="")
    subject_path = models.CharField(max_length=300, blank=True, default="")
    attributes = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=10, choices=REQUEST_STATUS_CHOICES, default=RequestStatus.PENDING.value
    )
    current_step_no = models.PositiveSmallIntegerField(default=1)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", db_column="requested_by"
    )
    requested_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    # Calendar snapshot: deadlines of later steps use the calendar the request started with.
    calendar_location = models.ForeignKey(
        "tenancy.Location",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="calendar_location_id",
    )
    time_zone = models.CharField(max_length=64)

    class Meta:
        db_table = schema_table("core", "approval_request")
        constraints = [
            models.UniqueConstraint(
                "subject_type",
                "subject_id",
                condition=Q(status=RequestStatus.PENDING.value),
                name="approval_request_one_pending_uq",
            ),
            models.CheckConstraint(
                condition=_in("status", RequestStatus), name="approval_request_status_chk"
            ),
            models.CheckConstraint(
                condition=(Q(status=RequestStatus.PENDING.value) & Q(completed_at__isnull=True))
                | (~Q(status=RequestStatus.PENDING.value) & Q(completed_at__isnull=False)),
                name="approval_request_completed_chk",
            ),
            models.CheckConstraint(
                condition=Q(subject_type__regex=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"),
                name="approval_request_subject_type_fmt",
            ),
        ]
        indexes = [
            models.Index(
                F("company"), F("status"), F("requested_at").desc(), name="approval_request_company_ix"
            ),
            models.Index(fields=["requested_by", "status"], name="approval_request_requester_ix"),
            models.Index(fields=["subject_type", "subject_id"], name="approval_request_subject_ix"),
        ]

    def __str__(self) -> str:
        return f"{self.doc_type} {self.subject_ref} [{self.status}]"

    @property
    def is_pending(self) -> bool:
        return self.status == RequestStatus.PENDING.value


class ApprovalStep(CompanyScopedModel):
    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.PROTECT, related_name="steps", db_column="request_id"
    )
    step_no = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=120)
    approver_type = models.CharField(max_length=10, choices=APPROVER_TYPE_CHOICES)
    approver_roles = ArrayField(**_ROLE_ARRAY)
    approver_scope = models.CharField(max_length=15, choices=APPROVER_SCOPE_CHOICES)
    approver_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="approver_user_id",
    )
    due_business_days = models.PositiveSmallIntegerField()
    escalate_to_roles = ArrayField(**_ROLE_ARRAY)
    escalate_to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="escalate_to_user_id",
    )
    escalate_scope = models.CharField(max_length=15, choices=APPROVER_SCOPE_CHOICES)
    escalate_after_business_days = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=STEP_STATUS_CHOICES, default=StepStatus.WAITING.value)
    activated_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    escalate_at = models.DateTimeField(null=True, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="decided_by",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_comment = models.TextField(blank=True, default="")

    class Meta:
        db_table = schema_table("core", "approval_step")
        constraints = [
            models.UniqueConstraint("request", "step_no", name="approval_step_no_uq"),
            models.CheckConstraint(condition=_in("status", StepStatus), name="approval_step_status_chk"),
            models.CheckConstraint(
                condition=~Q(status=StepStatus.PENDING.value)
                | (Q(activated_at__isnull=False) & Q(due_at__isnull=False)),
                name="approval_step_pending_dates_chk",
            ),
            models.CheckConstraint(
                condition=~Q(
                    status__in=[
                        StepStatus.APPROVED.value,
                        StepStatus.REJECTED.value,
                        StepStatus.RETURNED.value,
                    ]
                )
                | (Q(decided_by__isnull=False) & Q(decided_at__isnull=False)),
                name="approval_step_decision_chk",
            ),
            *_step_definition_checks("approval_step"),
        ]
        indexes = [
            models.Index(fields=["status", "due_at"], name="approval_step_due_ix"),
            models.Index(fields=["status", "escalate_at"], name="approval_step_escalate_ix"),
        ]
        ordering = ["request", "step_no"]

    @property
    def has_escalation(self) -> bool:
        return bool(self.escalate_to_roles) or self.escalate_to_user_id is not None


class ApprovalStepApprover(CompanyScopedModel):
    """Who may decide a step: resolved at activation, extended by escalation, and kept up to date
    while the step waits. Someone who no longer may is marked (``removed_at``), never deleted."""

    step = models.ForeignKey(
        ApprovalStep, on_delete=models.PROTECT, related_name="approvers", db_column="step_id"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", db_column="user_id"
    )
    source = models.CharField(max_length=12, choices=APPROVER_SOURCE_CHOICES)
    on_behalf_of = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="on_behalf_of_id",
    )
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "approval_step_approver")
        constraints = [
            models.UniqueConstraint("step", "user", name="approval_step_approver_uq"),
            models.CheckConstraint(
                condition=_in("source", ApproverSource), name="approval_step_approver_src_chk"
            ),
            models.CheckConstraint(
                condition=Q(source=ApproverSource.DELEGATION.value, on_behalf_of__isnull=False)
                | (~Q(source=ApproverSource.DELEGATION.value) & Q(on_behalf_of__isnull=True)),
                name="approval_step_approver_for_chk",
            ),
        ]
        indexes = [models.Index(fields=["user", "step"], name="approval_step_approver_user_ix")]


class ApprovalAction(CompanyScopedModel):
    """Timeline of a request. Append-only (a trigger refuses UPDATE and DELETE).

    Not written to the general audit log as well: this table *is* the approval audit trail, and
    every status change it describes is audited on the request and step rows.
    """

    audit_enabled = False

    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.PROTECT, related_name="actions", db_column="request_id"
    )
    step = models.ForeignKey(
        ApprovalStep, on_delete=models.PROTECT, null=True, blank=True, related_name="+", db_column="step_id"
    )
    action = models.CharField(max_length=20, choices=ACTION_TYPE_CHOICES)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="actor_id",
    )
    on_behalf_of = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="on_behalf_of_id",
        help_text="The approver for whom the actor stood in",
    )
    comment = models.TextField(blank=True, default="")
    occurred_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = schema_table("core", "approval_action")
        constraints = [
            models.CheckConstraint(condition=_in("action", ActionType), name="approval_action_type_chk"),
        ]
        indexes = [models.Index(fields=["request", "occurred_at"], name="approval_action_request_ix")]
        ordering = ["occurred_at", "created_at"]
