from __future__ import annotations

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from fortunex.platform.access.domain.rules import MAX_REASON, MIN_REASON
from fortunex.platform.access.models import BusinessTeam, Delegation

DELEGATION_STATUS_CHOICES = [
    ("PLANNED", "Planned"),
    ("ACTIVE", "Active"),
    ("OVER", "Over"),
    ("ENDED", "Ended early"),
]


class BusinessTeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessTeam
        fields = ("id", "code", "name", "product_focus")


class PersonRefSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    display_name = serializers.CharField()
    job_title = serializers.CharField()


class RoleRefSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()


class CompanyRefSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField(source="legal_name")


class DelegationSerializer(serializers.ModelSerializer):
    delegator = PersonRefSerializer(read_only=True)
    delegate = PersonRefSerializer(read_only=True)
    role = RoleRefSerializer(read_only=True, allow_null=True)
    company = CompanyRefSerializer(read_only=True, allow_null=True)
    status = serializers.SerializerMethodField()
    can_end = serializers.SerializerMethodField()

    class Meta:
        model = Delegation
        fields = (
            "id",
            "delegator",
            "delegate",
            "role",
            "company",
            "starts_on",
            "ends_on",
            "reason",
            "status",
            "can_end",
            "revoked_at",
            "revoke_reason",
            "row_version",
        )
        read_only_fields = fields

    def _status(self, obj: Delegation) -> str:
        today = timezone.localdate()
        if obj.revoked_at is not None:
            return "ENDED"
        if obj.ends_on < today:
            return "OVER"
        return "PLANNED" if obj.starts_on > today else "ACTIVE"

    @extend_schema_field(serializers.ChoiceField(choices=DELEGATION_STATUS_CHOICES))
    def get_status(self, obj: Delegation) -> str:
        return self._status(obj)

    def get_can_end(self, obj: Delegation) -> bool:
        mine = obj.delegator_id == self.context["user_id"]
        return (mine or self.context["may_manage"]) and self._status(obj) in ("PLANNED", "ACTIVE")


class NewDelegationSerializer(serializers.Serializer):
    delegator_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    delegate_id = serializers.UUIDField()
    role = serializers.CharField(required=False, allow_null=True, default=None, max_length=30)
    company_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()
    reason = serializers.CharField(min_length=MIN_REASON, max_length=MAX_REASON)


class EndDelegationSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=MIN_REASON, max_length=MAX_REASON)


class DelegationOptionsSerializer(serializers.Serializer):
    max_days = serializers.IntegerField()
    can_manage = serializers.BooleanField(help_text="May arrange a stand-in for someone else")
    approvers = PersonRefSerializer(many=True, help_text="Only for who may arrange it for others")
    roles = RoleRefSerializer(many=True)
    companies = CompanyRefSerializer(many=True)
    people = PersonRefSerializer(many=True, help_text="Who may stand in")
