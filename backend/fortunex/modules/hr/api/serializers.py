from __future__ import annotations

from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from fortunex.modules.hr.models import Employee
from fortunex.shared_kernel.application.context import current_context

SIGN_IN_CHOICES = [
    ("NO_LOGIN", "No login"),
    ("NO_PASSWORD", "Login without a password"),
    ("FIRST_PASSWORD", "First password handed out"),
    ("FIRST_PASSWORD_OVER", "First password has run out"),
    ("READY", "Can sign in"),
    ("DISABLED", "Login disabled"),
]


class EmployeeSerializer(serializers.ModelSerializer):
    reports_to = serializers.CharField(source="reports_to.full_name", default=None, allow_null=True)
    sign_in = serializers.SerializerMethodField()
    last_seen_at = serializers.DateTimeField(source="user.last_seen_at", default=None, allow_null=True)

    is_me = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = (
            "id",
            "employee_no",
            "full_name",
            "position",
            "department",
            "section",
            "employment_status",
            "joined_on",
            "work_email",
            "reports_to",
            "sign_in",
            "last_seen_at",
            "is_me",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=SIGN_IN_CHOICES))
    def get_sign_in(self, row: Employee) -> str:
        user = row.user
        if user is None:
            return "NO_LOGIN"
        if not user.is_active:
            return "DISABLED"
        credential = getattr(user, "credential", None)
        if credential is not None and credential.must_change and not user.entra_object_id:
            over = credential.expires_at is None or credential.expires_at <= timezone.now()
            return "FIRST_PASSWORD_OVER" if over else "FIRST_PASSWORD"
        return "READY" if credential is not None or user.entra_object_id else "NO_PASSWORD"

    def get_is_me(self, row: Employee) -> bool:
        ctx = current_context()
        return ctx is not None and row.user_id is not None and row.user_id == ctx.user_id


class DepartmentsSerializer(serializers.Serializer):
    departments = serializers.ListField(child=serializers.CharField())


class FirstPasswordSerializer(serializers.Serializer):
    sign_in_name = serializers.CharField()
    password = serializers.CharField(help_text="Shown once; stored nowhere")
    valid_until = serializers.DateTimeField()
