"""AI Platform Core API shapes (guide docs/modules/ai-platform-core.md §5)."""

from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from fortunex.platform.ai.models import (
    BAND_CHOICES,
    DRAFT_STATUS_CHOICES,
    ENGINE_CHOICES,
    LEVEL_CHOICES,
    RUN_STATUS_CHOICES,
    TYPE_SOURCE_CHOICES,
    AutomationPolicy,
    CompanySetting,
    Draft,
    ExtractionField,
    ExtractionRun,
)

CHANGE_OP_CHOICES = [
    ("replace", "Replace"),
    ("add_line", "Add line"),
    ("remove_line", "Remove line"),
    ("confirm", "Confirm"),
]


def _user(user: Any) -> dict[str, str] | None:
    if user is None:
        return None
    name = getattr(user, "display_name", "") or getattr(user, "email", "") or str(user.pk)
    return {"id": str(user.pk), "name": name}


class AiUserSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class AiStatusSerializer(serializers.Serializer):
    provider = serializers.CharField()
    model = serializers.CharField()
    enabled = serializers.BooleanField()
    available = serializers.BooleanField()
    budget_usd = serializers.DecimalField(max_digits=12, decimal_places=2)
    spent_usd = serializers.DecimalField(max_digits=12, decimal_places=6)


class ExtractionRunSerializer(serializers.ModelSerializer):
    status = serializers.ChoiceField(choices=RUN_STATUS_CHOICES)
    engine = serializers.ChoiceField(choices=ENGINE_CHOICES, allow_blank=True)
    type_source = serializers.ChoiceField(choices=TYPE_SOURCE_CHOICES, allow_blank=True)
    document_title = serializers.CharField(source="document.title")
    file_name = serializers.CharField(source="version.original_name")
    version_no = serializers.IntegerField(source="version.version_no")
    draft_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ExtractionRun
        fields = (
            "id",
            "document_id",
            "version_id",
            "document_title",
            "file_name",
            "version_no",
            "trigger",
            "status",
            "attempts",
            "doc_type",
            "type_source",
            "classification_confidence",
            "classification",
            "engine",
            "reader",
            "buyer_format",
            "schema_name",
            "model",
            "checks",
            "record_count",
            "draft_count",
            "error_code",
            "error_message",
            "created_at",
            "started_at",
            "finished_at",
        )


class DraftListSerializer(serializers.ModelSerializer):
    status = serializers.ChoiceField(choices=DRAFT_STATUS_CHOICES)
    band = serializers.ChoiceField(choices=BAND_CHOICES)
    engine = serializers.ChoiceField(choices=ENGINE_CHOICES)
    file_name = serializers.CharField(source="version.original_name")
    buyer_name = serializers.SerializerMethodField()
    total_quantity = serializers.SerializerMethodField()
    total_amount = serializers.SerializerMethodField()
    currency = serializers.SerializerMethodField()
    business_team = serializers.SerializerMethodField()

    class Meta:
        model = Draft
        fields = (
            "id",
            "run_id",
            "document_id",
            "version_id",
            "record_no",
            "doc_type",
            "reference",
            "title",
            "file_name",
            "buyer_name",
            "total_quantity",
            "total_amount",
            "currency",
            "business_team",
            "engine",
            "reader",
            "confidence",
            "band",
            "blocking",
            "status",
            "status_reason",
            "correction_count",
            "created_at",
            "row_version",
        )

    @extend_schema_field(AiUserSerializer(allow_null=True))
    def get_business_team(self, obj: Draft) -> dict[str, str] | None:
        team = obj.business_team
        return {"id": str(team.pk), "name": team.name} if team else None

    def get_buyer_name(self, obj: Draft) -> str:
        return str(obj.payload.get("buyer_name") or "")

    def get_total_quantity(self, obj: Draft) -> float | None:
        value = obj.payload.get("total_quantity")
        return float(value) if isinstance(value, int | float) else None

    def get_total_amount(self, obj: Draft) -> float | None:
        value = obj.payload.get("total_amount")
        return float(value) if isinstance(value, int | float) else None

    def get_currency(self, obj: Draft) -> str:
        return str(obj.payload.get("currency") or "")


class ExtractionFieldSerializer(serializers.ModelSerializer):
    corrected_by = serializers.SerializerMethodField()

    class Meta:
        model = ExtractionField
        fields = (
            "path",
            "label",
            "position",
            "required",
            "extracted_value",
            "value",
            "support",
            "match_score",
            "rule_cap",
            "confidence",
            "locator",
            "corrected",
            "corrected_by",
            "corrected_at",
        )

    def get_corrected_by(self, obj: ExtractionField) -> dict[str, str] | None:
        return _user(obj.corrected_by)


class DraftDetailSerializer(DraftListSerializer):
    fields_ = serializers.SerializerMethodField(method_name="get_field_rows")
    reviewed_by = serializers.SerializerMethodField()
    submitted_by = serializers.SerializerMethodField()
    green_threshold = serializers.SerializerMethodField()
    amber_threshold = serializers.SerializerMethodField()
    target = serializers.SerializerMethodField()
    can_review = serializers.SerializerMethodField()
    run = ExtractionRunSerializer(read_only=True)

    class Meta(DraftListSerializer.Meta):
        fields: tuple[str, ...] = (  # type: ignore[assignment]
            *DraftListSerializer.Meta.fields,
            "schema_name",
            "payload",
            "extracted_payload",
            "reader_checks",
            "validation_issues",
            "rule_results",
            "matches",
            "classification_confidence",
            "reviewed_by",
            "reviewed_at",
            "submitted_by",
            "submitted_at",
            "approval_request_id",
            "decided_at",
            "target_subject_type",
            "saved_subject_id",
            "saved_ref",
            "saved_path",
            "green_threshold",
            "amber_threshold",
            "target",
            "can_review",
            "run",
            "fields_",
        )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._fields_rows = kwargs.pop("field_rows", None)
        self._thresholds = kwargs.pop("thresholds", None)
        self._can_review = bool(kwargs.pop("can_review", False))
        super().__init__(*args, **kwargs)

    def get_field_rows(self, obj: Draft) -> list[dict[str, Any]]:
        rows = self._fields_rows if self._fields_rows is not None else obj.fields.all()
        return list(ExtractionFieldSerializer(rows, many=True).data)

    def get_reviewed_by(self, obj: Draft) -> dict[str, str] | None:
        return _user(obj.reviewed_by)

    def get_submitted_by(self, obj: Draft) -> dict[str, str] | None:
        return _user(obj.submitted_by)

    def get_can_review(self, obj: Draft) -> bool:
        return self._can_review

    def get_green_threshold(self, obj: Draft) -> int:
        return self._thresholds.green if self._thresholds else 90

    def get_amber_threshold(self, obj: Draft) -> int:
        return self._thresholds.amber if self._thresholds else 60

    def get_target(self, obj: Draft) -> dict[str, str] | None:
        from fortunex.platform.ai.targets import target_for

        target = target_for(obj.doc_type)
        return {"subject_type": target.subject_type, "label": target.label} if target else None

    def to_representation(self, instance: Draft) -> dict[str, Any]:
        data = super().to_representation(instance)
        data["fields"] = data.pop("fields_")
        return data


class DraftChangeSerializer(serializers.Serializer):
    op = serializers.ChoiceField(choices=CHANGE_OP_CHOICES)
    path = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    value = serializers.JSONField(required=False, allow_null=True, default=None)


class DraftCorrectionSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)
    changes = DraftChangeSerializer(many=True)


class AiRowVersionSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)


class DraftRejectSerializer(AiRowVersionSerializer):
    reason = serializers.CharField(max_length=500)


class CompanySettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanySetting
        fields = ("ai_enabled", "monthly_budget_usd", "row_version", "updated_at")


class CompanySettingUpdateSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    ai_enabled = serializers.BooleanField()
    monthly_budget_usd = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True, default=None
    )


class AutomationPolicySerializer(serializers.ModelSerializer):
    level = serializers.ChoiceField(choices=LEVEL_CHOICES)
    has_extractor = serializers.BooleanField(read_only=True, default=False)
    has_target = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = AutomationPolicy
        fields = (
            "doc_type",
            "level",
            "green_threshold",
            "amber_threshold",
            "note",
            "has_extractor",
            "has_target",
        )


class AutomationPolicyUpdateSerializer(serializers.Serializer):
    level = serializers.ChoiceField(choices=LEVEL_CHOICES)
    green_threshold = serializers.IntegerField(min_value=2, max_value=100)
    amber_threshold = serializers.IntegerField(min_value=1, max_value=99)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
