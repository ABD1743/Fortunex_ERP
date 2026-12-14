from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from fortunex.platform.documents.domain.rules import MAX_FILES_PER_REQUEST
from fortunex.platform.documents.models import (
    Document,
    DocumentJob,
    DocumentType,
    DocumentVersion,
    IntakeBatch,
    IntakeItem,
)


class DocumentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentType
        fields = ("code", "name", "description", "auto_detect")


class VersionRefSerializer(serializers.Serializer):
    """A version in another document (duplicate, container)."""

    id = serializers.UUIDField()
    version_no = serializers.IntegerField()
    document_id = serializers.UUIDField()
    document_title = serializers.CharField(source="document.title")


def _readable_ref(version: DocumentVersion | None, context: dict[str, Any]) -> dict[str, Any] | None:
    """Another document's version, or nothing when the person may not see that document."""
    if version is None or version.document_id not in context.get("readable", ()):
        return None
    return dict(VersionRefSerializer(version).data)


class VersionSerializer(serializers.ModelSerializer):
    scan_status = serializers.CharField(source="file.scan_status")
    scan_detail = serializers.CharField(source="file.scan_detail")
    text_status = serializers.CharField(source="file.text_status")
    page_count = serializers.IntegerField(source="file.page_count", allow_null=True)
    sheet_count = serializers.IntegerField(source="file.sheet_count", allow_null=True)
    ocr_pages = serializers.IntegerField(source="file.ocr_pages")
    read_notes = serializers.ListField(source="file.read_notes", child=serializers.CharField())
    possible_duplicate_of = serializers.SerializerMethodField()
    uploaded_by_id = serializers.UUIDField(source="created_by_id", allow_null=True)
    parent_id = serializers.UUIDField(allow_null=True)
    classification = serializers.JSONField()
    references = serializers.ListField(child=serializers.CharField())

    class Meta:
        model = DocumentVersion
        fields = (
            "id",
            "version_no",
            "original_name",
            "size_bytes",
            "kind",
            "source",
            "parent_id",
            "comment",
            "status",
            "status_reason",
            "detected_type",
            "detected_confidence",
            "classification",
            "references",
            "possible_duplicate_of",
            "scan_status",
            "scan_detail",
            "text_status",
            "page_count",
            "sheet_count",
            "ocr_pages",
            "read_notes",
            "uploaded_by_id",
            "created_at",
            "processed_at",
        )

    @extend_schema_field(VersionRefSerializer(allow_null=True))
    def get_possible_duplicate_of(self, version: DocumentVersion) -> dict[str, Any] | None:
        return _readable_ref(version.possible_duplicate_of, self.context)


class CurrentVersionSerializer(serializers.ModelSerializer):
    scan_status = serializers.CharField(source="file.scan_status")

    class Meta:
        model = DocumentVersion
        fields = (
            "id",
            "version_no",
            "original_name",
            "size_bytes",
            "kind",
            "status",
            "status_reason",
            "scan_status",
        )


class TeamNameSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class DocumentSerializer(serializers.ModelSerializer):
    doc_type = serializers.CharField(source="doc_type.code", allow_null=True, default=None)
    doc_type_name = serializers.CharField(source="doc_type.name", allow_null=True, default=None)
    current_version = CurrentVersionSerializer(allow_null=True)
    references = serializers.ListField(child=serializers.CharField())
    business_team = serializers.SerializerMethodField()
    created_by_id = serializers.UUIDField(allow_null=True)

    class Meta:
        model = Document
        fields: tuple[str, ...] = (
            "id",
            "company_id",
            "title",
            "doc_type",
            "doc_type_name",
            "type_source",
            "type_confidence",
            "status",
            "subject_type",
            "subject_id",
            "version_count",
            "current_version",
            "references",
            "business_team",
            "ai_generated",
            "ai_confidence",
            "ai_reviewed_by",
            "ai_reviewed_at",
            "created_at",
            "created_by_id",
            "row_version",
        )

    @extend_schema_field(TeamNameSerializer(allow_null=True))
    def get_business_team(self, document: Document) -> dict[str, str] | None:
        team = document.business_team
        return {"id": str(team.pk), "name": team.name} if team else None


class DocumentDetailSerializer(DocumentSerializer):
    versions = serializers.SerializerMethodField()
    allowed_actions = serializers.SerializerMethodField()

    class Meta(DocumentSerializer.Meta):
        fields = (*DocumentSerializer.Meta.fields, "versions", "allowed_actions")

    @extend_schema_field(VersionSerializer(many=True))
    def get_versions(self, document: Document) -> list[dict[str, Any]]:
        versions = self.context["versions"]
        return list(VersionSerializer(versions, many=True, context=self.context).data)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_allowed_actions(self, document: Document) -> list[str]:
        """``change`` (title, type, version, archive) and ``set_team``."""
        return list(self.context["allowed_actions"])


class DocumentUpdateSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)
    title = serializers.CharField(required=False, max_length=200, allow_blank=False)
    doc_type = serializers.CharField(required=False, max_length=40)
    business_team_id = serializers.UUIDField(
        required=False, allow_null=True, help_text="Give the document to a team; null takes the team away"
    )


class RowVersionSerializer(serializers.Serializer):
    row_version = serializers.IntegerField(min_value=1)


class UploadSerializer(serializers.Serializer):
    """multipart/form-data: one or more ``files`` and optional settings for all of them."""

    files = serializers.ListField(
        child=serializers.FileField(allow_empty_file=True, use_url=False),
        min_length=1,
        max_length=MAX_FILES_PER_REQUEST,
    )
    doc_type = serializers.CharField(required=False, allow_blank=True, max_length=40)
    subject_type = serializers.CharField(required=False, allow_blank=True, max_length=60)
    subject_id = serializers.UUIDField(required=False, allow_null=True)
    business_team_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text="Left out: your team, when you have exactly one. Empty: no team yet.",
    )
    comment = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if bool(attrs.get("subject_type")) != bool(attrs.get("subject_id")):
            raise serializers.ValidationError(
                {"subject_id": ["Give both subject_type and subject_id, or neither."]}
            )
        return attrs


class NewVersionSerializer(serializers.Serializer):
    file = serializers.FileField(allow_empty_file=True, use_url=False)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=500)


class IntakeVersionSerializer(serializers.ModelSerializer):
    document_id = serializers.UUIDField()
    document_title = serializers.CharField(source="document.title")

    class Meta:
        model = DocumentVersion
        fields = (
            "id",
            "version_no",
            "document_id",
            "document_title",
            "status",
            "status_reason",
            "detected_type",
        )


class IntakeItemSerializer(serializers.ModelSerializer):
    parent_id = serializers.UUIDField(allow_null=True)
    version = IntakeVersionSerializer(allow_null=True)
    duplicate_of = serializers.SerializerMethodField()

    class Meta:
        model = IntakeItem
        fields = (
            "id",
            "parent_id",
            "original_name",
            "size_bytes",
            "outcome",
            "reason_code",
            "reason",
            "version",
            "duplicate_of",
        )

    @extend_schema_field(VersionRefSerializer(allow_null=True))
    def get_duplicate_of(self, item: IntakeItem) -> dict[str, Any] | None:
        return _readable_ref(item.duplicate_of, self.context)


class IntakeBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = IntakeBatch
        fields: tuple[str, ...] = (
            "id",
            "company_id",
            "source",
            "mailbox",
            "sender",
            "subject",
            "received_at",
            "file_count",
            "accepted_count",
            "duplicate_count",
            "rejected_count",
        )


class IntakeBatchDetailSerializer(IntakeBatchSerializer):
    items = serializers.SerializerMethodField()

    class Meta(IntakeBatchSerializer.Meta):
        fields = (*IntakeBatchSerializer.Meta.fields, "items")

    def get_items(self, batch: IntakeBatch) -> list[dict[str, Any]]:
        return list(IntakeItemSerializer(self.context["items"], many=True, context=self.context).data)


class DownloadLinkSerializer(serializers.Serializer):
    url = serializers.CharField()
    expires_at = serializers.DateTimeField()


class TextPageSerializer(serializers.Serializer):
    no = serializers.IntegerField()
    method = serializers.CharField(help_text="How the text was obtained: TEXT (file) or OCR.")
    text = serializers.CharField(allow_blank=True)


class TextSheetSerializer(serializers.Serializer):
    name = serializers.CharField()
    rows = serializers.ListField(child=serializers.ListField(child=serializers.CharField(allow_blank=True)))
    row_count = serializers.IntegerField()


class TextPreviewSerializer(serializers.Serializer):
    pages = TextPageSerializer(many=True)
    sheets = TextSheetSerializer(many=True)
    notes = serializers.ListField(child=serializers.CharField())
    truncated = serializers.BooleanField()


class JobSerializer(serializers.ModelSerializer):
    version_id = serializers.UUIDField()
    document_id = serializers.UUIDField(source="version.document_id")
    document_title = serializers.CharField(source="version.document.title")
    original_name = serializers.CharField(source="version.original_name")
    version_status = serializers.CharField(source="version.status")

    class Meta:
        model = DocumentJob
        fields = (
            "id",
            "stage",
            "status",
            "attempts",
            "next_attempt_at",
            "started_at",
            "finished_at",
            "last_error",
            "version_id",
            "version_status",
            "document_id",
            "document_title",
            "original_name",
            "created_at",
        )
