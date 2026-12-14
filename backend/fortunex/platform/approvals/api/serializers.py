from __future__ import annotations

from typing import Any

from django.utils import timezone
from rest_framework import serializers

from fortunex.platform.approvals import selectors
from fortunex.platform.approvals.domain.rules import MAX_BUSINESS_DAYS, MAX_STEPS
from fortunex.platform.approvals.models import (
    ApprovalAction,
    ApprovalPolicy,
    ApprovalPolicyStep,
    ApprovalRequest,
    ApprovalStep,
    ApprovalStepApprover,
)
from fortunex.platform.approvals.policies import PolicySpec, StepSpec
from fortunex.platform.approvals.services import MAX_COMMENT


class UserRefSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    display_name = serializers.CharField()


def _user(user: Any) -> dict[str, Any] | None:
    return {"id": user.pk, "display_name": user.display_name} if user is not None else None


class CurrentStepSerializer(serializers.Serializer):
    step_no = serializers.IntegerField()
    name = serializers.CharField()
    due_at = serializers.DateTimeField(allow_null=True)
    is_overdue = serializers.BooleanField()
    is_escalated = serializers.BooleanField()


def _current_step(request: ApprovalRequest) -> dict[str, Any] | None:
    step = selectors.current_step(request)
    if step is None or not request.is_pending:
        return None
    return {
        "step_no": step.step_no,
        "name": step.name,
        "due_at": step.due_at,
        "is_overdue": bool(step.due_at and step.due_at <= timezone.now()),
        "is_escalated": step.escalated_at is not None,
    }


class ApprovalRequestListSerializer(serializers.ModelSerializer):
    company_id = serializers.UUIDField(read_only=True)
    company_code = serializers.CharField(source="company.code", read_only=True)
    requested_by = serializers.SerializerMethodField()
    current_step = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalRequest
        fields = [
            "id",
            "company_id",
            "company_code",
            "doc_type",
            "policy_code",
            "subject_type",
            "subject_id",
            "subject_ref",
            "subject_title",
            "subject_path",
            "status",
            "current_step_no",
            "current_step",
            "requested_by",
            "requested_at",
            "completed_at",
            "row_version",
        ]
        read_only_fields = fields

    def get_requested_by(self, obj: ApprovalRequest) -> dict[str, Any] | None:
        return _user(obj.requested_by)

    def get_current_step(self, obj: ApprovalRequest) -> dict[str, Any] | None:
        return _current_step(obj)


class ApproverSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    on_behalf_of = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalStepApprover
        fields = ["user", "source", "on_behalf_of", "created_at"]
        read_only_fields = fields

    def get_user(self, obj: ApprovalStepApprover) -> dict[str, Any] | None:
        return _user(obj.user)

    def get_on_behalf_of(self, obj: ApprovalStepApprover) -> dict[str, Any] | None:
        return _user(obj.on_behalf_of)


class ApprovalStepSerializer(serializers.ModelSerializer):
    decided_by = serializers.SerializerMethodField()
    approvers = ApproverSerializer(many=True, read_only=True)

    class Meta:
        model = ApprovalStep
        fields = [
            "id",
            "step_no",
            "name",
            "status",
            "approver_type",
            "approver_roles",
            "approver_scope",
            "due_business_days",
            "activated_at",
            "due_at",
            "escalate_at",
            "reminded_at",
            "escalated_at",
            "decided_by",
            "decided_at",
            "decision_comment",
            "approvers",
        ]
        read_only_fields = fields

    def get_decided_by(self, obj: ApprovalStep) -> dict[str, Any] | None:
        return _user(obj.decided_by)


class ApprovalActionSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    on_behalf_of = serializers.SerializerMethodField()
    step_no = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalAction
        fields = ["id", "action", "actor", "on_behalf_of", "step_no", "comment", "occurred_at"]
        read_only_fields = fields

    def get_actor(self, obj: ApprovalAction) -> dict[str, Any] | None:
        return _user(obj.actor)

    def get_on_behalf_of(self, obj: ApprovalAction) -> dict[str, Any] | None:
        return _user(obj.on_behalf_of)

    def get_step_no(self, obj: ApprovalAction) -> int | None:
        return obj.step.step_no if obj.step else None


class ApprovalRequestDetailSerializer(ApprovalRequestListSerializer):
    steps = ApprovalStepSerializer(many=True, read_only=True)
    actions = ApprovalActionSerializer(many=True, read_only=True)
    available_actions = serializers.SerializerMethodField()

    class Meta(ApprovalRequestListSerializer.Meta):
        fields = [
            *ApprovalRequestListSerializer.Meta.fields,
            "attributes",
            "time_zone",
            "steps",
            "actions",
            "available_actions",
        ]
        read_only_fields = fields

    def get_available_actions(self, obj: ApprovalRequest) -> list[str]:
        user_id = self.context["user_id"]
        return selectors.available_actions(obj, user_id)


class InboxItemSerializer(serializers.ModelSerializer):
    step_id = serializers.UUIDField(source="id", read_only=True)
    request = ApprovalRequestListSerializer(read_only=True)
    is_overdue = serializers.SerializerMethodField()
    is_escalated = serializers.SerializerMethodField()
    on_behalf_of = serializers.CharField(source="on_behalf_of_name", read_only=True, allow_null=True)

    class Meta:
        model = ApprovalStep
        fields = [
            "step_id",
            "step_no",
            "name",
            "due_at",
            "escalate_at",
            "is_overdue",
            "is_escalated",
            "on_behalf_of",
            "request",
        ]
        read_only_fields = fields

    def get_is_overdue(self, obj: ApprovalStep) -> bool:
        return bool(obj.due_at and obj.due_at <= timezone.now())

    def get_is_escalated(self, obj: ApprovalStep) -> bool:
        return obj.escalated_at is not None


class DecisionSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)
    comment = serializers.CharField(max_length=MAX_COMMENT, required=False, allow_blank=True, default="")


# --- policies -----------------------------------------------------------------------------------
class PolicyStepSerializer(serializers.ModelSerializer):
    approver_user_id = serializers.UUIDField(required=False, allow_null=True)
    escalate_to_user_id = serializers.UUIDField(required=False, allow_null=True)
    approver_roles = serializers.ListField(
        child=serializers.CharField(max_length=30), required=False, max_length=10
    )
    escalate_to_roles = serializers.ListField(
        child=serializers.CharField(max_length=30), required=False, max_length=10
    )
    due_business_days = serializers.IntegerField(min_value=0, max_value=MAX_BUSINESS_DAYS, default=0)
    escalate_after_business_days = serializers.IntegerField(
        min_value=0, max_value=MAX_BUSINESS_DAYS, default=1
    )

    class Meta:
        model = ApprovalPolicyStep
        fields = [
            "step_no",
            "name",
            "approver_type",
            "approver_roles",
            "approver_scope",
            "approver_user_id",
            "due_business_days",
            "escalate_to_roles",
            "escalate_to_user_id",
            "escalate_scope",
            "escalate_after_business_days",
        ]


class ApprovalPolicySerializer(serializers.ModelSerializer):
    steps = PolicyStepSerializer(many=True)
    calendar_location_id = serializers.UUIDField(required=False, allow_null=True)
    condition = serializers.JSONField(required=False, default=dict)
    row_version = serializers.IntegerField(required=False, min_value=1)

    class Meta:
        model = ApprovalPolicy
        fields = [
            "id",
            "code",
            "name",
            "doc_type",
            "condition",
            "priority",
            "calendar_location_id",
            "require_distinct_approvers",
            "description",
            "is_active",
            "steps",
            "row_version",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_at"]
        # Uniqueness is checked by the service (and the database), with a clear message.
        validators: list[Any] = []

    def validate_steps(self, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(value) > MAX_STEPS:
            raise serializers.ValidationError(f"At most {MAX_STEPS} steps.")
        return value

    def to_spec(self) -> PolicySpec:
        data = self.validated_data
        return PolicySpec(
            code=data["code"].strip().upper(),
            name=data["name"],
            doc_type=data["doc_type"].strip().upper(),
            condition=data.get("condition") or {},
            priority=data.get("priority", 0),
            calendar_location_id=data.get("calendar_location_id"),
            require_distinct_approvers=data.get("require_distinct_approvers", True),
            description=data.get("description", ""),
            is_active=data.get("is_active", True),
            steps=[
                StepSpec(
                    step_no=s["step_no"],
                    name=s["name"],
                    approver_type=s["approver_type"],
                    approver_roles=[r.strip().upper() for r in s.get("approver_roles", [])],
                    approver_scope=s.get("approver_scope", "COMPANY"),
                    approver_user_id=s.get("approver_user_id"),
                    due_business_days=s.get("due_business_days", 0),
                    escalate_to_roles=[r.strip().upper() for r in s.get("escalate_to_roles", [])],
                    escalate_to_user_id=s.get("escalate_to_user_id"),
                    escalate_scope=s.get("escalate_scope", "COMPANY"),
                    escalate_after_business_days=s.get("escalate_after_business_days", 1),
                )
                for s in data["steps"]
            ],
        )
