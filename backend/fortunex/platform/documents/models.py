"""Document and intake tables (schema ``core``, database design §7.18).

* ``core.document_type``      registered types; the classifier's codes plus manual attachment types.
* ``core.stored_file``        one row per distinct content (SHA-256) in the group: blob key, malware
                              verdict, what reading found. Shared by every document that holds it.
* ``core.document``           the business document: company, type, link to a record, current version.
* ``core.document_version``   each upload of a document; its own processing state and classification.
* ``core.intake_batch``       one upload request or one e-mail.
* ``core.intake_item``        each file received, with its outcome (accepted, duplicate, rejected).
* ``core.document_job``       the processing queue: one row per stage of a version.
* ``core.document_mailbox``   Graph delta cursor per intake mailbox.

Documents, versions and stored files are audited. Batches, items and jobs are operational logs
with their own history, so they are not.
"""

from __future__ import annotations

from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q
from django.utils import timezone

from fortunex.platform.documents.domain.classification import DocType
from fortunex.platform.documents.domain.rules import (
    MAX_ERROR,
    MAX_NAME,
    MAX_REASON,
    DocumentStatus,
    FileKind,
    JobStatus,
    Outcome,
    ScanStatus,
    Source,
    Stage,
    TextStatus,
    TypeSource,
    VersionStatus,
)
from fortunex.shared_kernel.infrastructure.models import (
    AIProvenanceMixin,
    BaseModel,
    CompanyScopedModel,
    GroupScopedModel,
    schema_table,
)
from fortunex.shared_kernel.infrastructure.scoping import ScopeColumns


def _choices(enum: type) -> list[tuple[str, str]]:
    return [(m.value, m.value.replace("_", " ").capitalize()) for m in enum]  # type: ignore[attr-defined]


def _in(field: str, enum: type) -> Q:
    return Q(**{f"{field}__in": [m.value for m in enum]})  # type: ignore[attr-defined]


SOURCE_CHOICES = _choices(Source)
OUTCOME_CHOICES = _choices(Outcome)
SCAN_STATUS_CHOICES = _choices(ScanStatus)
TEXT_STATUS_CHOICES = _choices(TextStatus)
VERSION_STATUS_CHOICES = _choices(VersionStatus)
DOCUMENT_STATUS_CHOICES = _choices(DocumentStatus)
TYPE_SOURCE_CHOICES = _choices(TypeSource)
STAGE_CHOICES = _choices(Stage)
JOB_STATUS_CHOICES = _choices(JobStatus)
FILE_KIND_CHOICES = _choices(FileKind)
DOC_TYPE_CODE_SQL = r"^[A-Z][A-Z0-9_]{1,39}$"
SHA256_SQL = r"^[0-9a-f]{64}$"


class DocumentType(GroupScopedModel):
    code = models.CharField(
        max_length=40, help_text="BUYER_PO, COST_SHEET … or a manual type such as QA_REPORT"
    )
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True, default="")
    auto_detect = models.BooleanField(default=False, help_text="Recognised by the classifier")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=100)

    class Meta:
        db_table = schema_table("core", "document_type")
        ordering = ("sort_order", "name")
        constraints = [
            models.UniqueConstraint(fields=["group", "code"], name="document_type_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=DOC_TYPE_CODE_SQL), name="document_type_code_chk"),
            models.CheckConstraint(
                condition=Q(auto_detect=False) | _in("code", DocType), name="document_type_auto_detect_chk"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class StoredFile(GroupScopedModel):
    sha256 = models.CharField(max_length=64)
    size_bytes = models.BigIntegerField()
    kind = models.CharField(max_length=10, choices=FILE_KIND_CHOICES)
    content_type = models.CharField(max_length=120)
    storage_key = models.CharField(max_length=200)
    scan_status = models.CharField(max_length=10, choices=SCAN_STATUS_CHOICES, default=ScanStatus.PENDING)
    scan_engine = models.CharField(max_length=40, blank=True, default="")
    scan_detail = models.CharField(max_length=MAX_ERROR, blank=True, default="")
    scanned_at = models.DateTimeField(null=True, blank=True)
    text_status = models.CharField(max_length=10, choices=TEXT_STATUS_CHOICES, default=TextStatus.PENDING)
    text_key = models.CharField(max_length=200, blank=True, default="")
    page_count = models.PositiveIntegerField(null=True, blank=True)
    sheet_count = models.PositiveIntegerField(null=True, blank=True)
    char_count = models.PositiveIntegerField(null=True, blank=True)
    ocr_pages = models.PositiveIntegerField(default=0)
    read_notes = models.JSONField(default=list, blank=True, help_text="What reading could not do, for people")

    class Meta:
        db_table = schema_table("core", "stored_file")
        constraints = [
            models.UniqueConstraint(fields=["group", "sha256"], name="stored_file_sha256_uq"),
            models.CheckConstraint(condition=Q(sha256__regex=SHA256_SQL), name="stored_file_sha256_chk"),
            models.CheckConstraint(condition=Q(size_bytes__gt=0), name="stored_file_size_chk"),
            models.CheckConstraint(condition=_in("kind", FileKind), name="stored_file_kind_chk"),
            models.CheckConstraint(condition=_in("scan_status", ScanStatus), name="stored_file_scan_chk"),
            models.CheckConstraint(condition=_in("text_status", TextStatus), name="stored_file_text_chk"),
            models.CheckConstraint(
                condition=Q(scan_status=ScanStatus.PENDING) | Q(scanned_at__isnull=False),
                name="stored_file_scanned_at_chk",
            ),
        ]

    @property
    def is_clean(self) -> bool:
        return self.scan_status == ScanStatus.CLEAN


class IntakeBatch(CompanyScopedModel):
    audit_enabled = False

    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    reference = models.CharField(
        max_length=300,
        blank=True,
        default="",
        help_text="E-mail Internet message id; makes mailbox intake idempotent",
    )
    mailbox = models.CharField(max_length=254, blank=True, default="")
    sender = models.CharField(max_length=254, blank=True, default="")
    subject = models.CharField(max_length=300, blank=True, default="")
    received_at = models.DateTimeField(default=timezone.now)
    file_count = models.PositiveIntegerField(default=0)
    accepted_count = models.PositiveIntegerField(default=0)
    duplicate_count = models.PositiveIntegerField(default=0)
    rejected_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = schema_table("core", "intake_batch")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "source", "reference"],
                condition=~Q(reference=""),
                name="intake_batch_reference_uq",
            ),
            models.CheckConstraint(condition=_in("source", Source), name="intake_batch_source_chk"),
        ]
        indexes = [
            models.Index(fields=["created_by", "-received_at"], name="intake_batch_mine_ix"),
            models.Index(fields=["company", "-received_at"], name="intake_batch_company_ix"),
        ]


class Document(CompanyScopedModel, AIProvenanceMixin):
    """A business document. ``doc_type`` is the type in force: from the classifier, the AI
    classifier ([AI] columns set) or a person (``type_source`` USER)."""

    title = models.CharField(max_length=MAX_NAME)
    doc_type = models.ForeignKey(
        DocumentType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="doc_type_id",
    )
    type_source = models.CharField(max_length=10, choices=TYPE_SOURCE_CHOICES, blank=True, default="")
    type_confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=10, choices=DOCUMENT_STATUS_CHOICES, default=DocumentStatus.ACTIVE)
    subject_type = models.CharField(max_length=60, blank=True, default="")
    subject_id = models.UUIDField(null=True, blank=True)
    current_version = models.ForeignKey(
        "DocumentVersion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="current_version_id",
    )
    version_count = models.PositiveIntegerField(default=0)
    references = models.JSONField(default=list, blank=True, help_text="KIND:VALUE of the current version")
    business_team = models.ForeignKey(
        "access.BusinessTeam",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="business_team_id",
        help_text="Empty = no team yet",
    )
    customer_party_id = models.UUIDField(
        null=True, blank=True, help_text="core.party, once the buyer is known; FK added by masters"
    )

    scope_columns = ScopeColumns()

    class Meta:
        db_table = schema_table("core", "document")
        constraints = [
            *AIProvenanceMixin.Meta.constraints,
            models.CheckConstraint(condition=_in("status", DocumentStatus), name="document_status_chk"),
            models.CheckConstraint(
                condition=Q(type_source="") | _in("type_source", TypeSource), name="document_type_source_chk"
            ),
            models.CheckConstraint(
                condition=(Q(doc_type__isnull=True) & Q(type_source=""))
                | (Q(doc_type__isnull=False) & ~Q(type_source="")),
                name="document_type_set_chk",
            ),
            models.CheckConstraint(
                condition=(Q(subject_type="") & Q(subject_id__isnull=True))
                | (~Q(subject_type="") & Q(subject_id__isnull=False)),
                name="document_subject_chk",
            ),
            models.CheckConstraint(
                condition=Q(type_confidence__isnull=True)
                | Q(type_confidence__gte=0, type_confidence__lte=100),
                name="document_type_confidence_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "status", "-created_at"], name="document_list_ix"),
            models.Index(fields=["company", "doc_type", "status"], name="document_type_ix"),
            models.Index(fields=["company", "business_team", "-created_at"], name="document_team_ix"),
            models.Index(
                fields=["customer_party_id"],
                name="document_customer_ix",
                condition=Q(customer_party_id__isnull=False),
            ),
            models.Index(fields=["subject_type", "subject_id"], name="document_subject_ix"),
            models.Index(fields=["company"], condition=Q(ai_generated=True), name="document_ai_ix"),
            GinIndex(fields=["references"], name="document_references_gin"),
        ]

    def __str__(self) -> str:
        return self.title


class DocumentVersion(CompanyScopedModel):
    scope_columns = Document.scope_columns.through("document")

    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="versions")
    version_no = models.PositiveIntegerField()
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="versions")
    sha256 = models.CharField(
        max_length=64, help_text="Copy of the file's hash for duplicate checks in the company"
    )
    original_name = models.CharField(max_length=MAX_NAME)
    size_bytes = models.BigIntegerField()
    kind = models.CharField(max_length=10, choices=FILE_KIND_CHOICES)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        help_text="The ZIP or e-mail this file came out of",
    )
    comment = models.CharField(max_length=500, blank=True, default="")
    status = models.CharField(max_length=15, choices=VERSION_STATUS_CHOICES, default=VersionStatus.RECEIVED)
    status_reason = models.CharField(max_length=MAX_REASON, blank=True, default="")
    detected_type = models.CharField(max_length=40, blank=True, default="")
    detected_confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    classification = models.JSONField(default=dict, blank=True)
    references = models.JSONField(default=list, blank=True)
    possible_duplicate_of = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "document_version")
        constraints = [
            models.UniqueConstraint(fields=["document", "version_no"], name="document_version_no_uq"),
            models.CheckConstraint(condition=Q(version_no__gte=1), name="document_version_no_chk"),
            models.CheckConstraint(condition=Q(sha256__regex=SHA256_SQL), name="document_version_sha256_chk"),
            models.CheckConstraint(
                condition=_in("status", VersionStatus), name="document_version_status_chk"
            ),
            models.CheckConstraint(condition=_in("source", Source), name="document_version_source_chk"),
            models.CheckConstraint(condition=_in("kind", FileKind), name="document_version_kind_chk"),
            models.CheckConstraint(
                condition=Q(detected_type="") | _in("detected_type", DocType),
                name="document_version_detected_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "sha256"], name="document_version_sha_ix"),
            models.Index(fields=["document", "-version_no"], name="document_version_doc_ix"),
            models.Index(fields=["company", "status"], name="document_version_status_ix"),
            GinIndex(fields=["references"], name="document_version_refs_gin"),
        ]


class IntakeItem(CompanyScopedModel):
    audit_enabled = False

    batch = models.ForeignKey(IntakeBatch, on_delete=models.CASCADE, related_name="items")
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="+", help_text="Container item"
    )
    original_name = models.CharField(max_length=MAX_NAME)
    size_bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    outcome = models.CharField(max_length=10, choices=OUTCOME_CHOICES)
    reason_code = models.CharField(max_length=40, blank=True, default="")
    reason = models.CharField(max_length=MAX_REASON, blank=True, default="")
    version = models.ForeignKey(
        DocumentVersion, on_delete=models.SET_NULL, null=True, blank=True, related_name="intake_items"
    )
    duplicate_of = models.ForeignKey(
        DocumentVersion, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = schema_table("core", "intake_item")
        ordering = ("created_at", "id")
        constraints = [
            models.CheckConstraint(condition=_in("outcome", Outcome), name="intake_item_outcome_chk"),
            models.CheckConstraint(
                condition=~Q(outcome=Outcome.REJECTED) | ~Q(reason_code=""), name="intake_item_reason_chk"
            ),
        ]
        indexes = [models.Index(fields=["batch", "created_at"], name="intake_item_batch_ix")]


class DocumentJob(CompanyScopedModel):
    audit_enabled = False
    scope_columns = Document.scope_columns.through("version__document")

    version = models.ForeignKey(DocumentVersion, on_delete=models.CASCADE, related_name="jobs")
    stage = models.CharField(max_length=10, choices=STAGE_CHOICES)
    status = models.CharField(max_length=10, choices=JOB_STATUS_CHOICES, default=JobStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=MAX_ERROR, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "document_job")
        constraints = [
            models.UniqueConstraint(fields=["version", "stage"], name="document_job_stage_uq"),
            models.CheckConstraint(condition=_in("stage", Stage), name="document_job_stage_chk"),
            models.CheckConstraint(condition=_in("status", JobStatus), name="document_job_status_chk"),
            models.CheckConstraint(
                condition=~Q(status=JobStatus.RUNNING) | Q(lease_until__isnull=False),
                name="document_job_lease_chk",
            ),
        ]
        indexes = [
            models.Index(
                fields=["next_attempt_at"], condition=Q(status=JobStatus.PENDING), name="document_job_due_ix"
            ),
            models.Index(
                fields=["lease_until"], condition=Q(status=JobStatus.RUNNING), name="document_job_lease_ix"
            ),
            models.Index(fields=["company", "status", "-created_at"], name="document_job_list_ix"),
        ]


class DocumentMailbox(BaseModel):
    """A shared mailbox read for attachments, with its Graph delta cursor (owner-role job only)."""

    audit_enabled = False

    mailbox = models.CharField(max_length=254, unique=True)
    company = models.ForeignKey("tenancy.Company", on_delete=models.PROTECT, related_name="+")
    delta_link = models.TextField(blank=True, default="")
    last_polled_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=MAX_ERROR, blank=True, default="")

    class Meta:
        db_table = schema_table("core", "document_mailbox")
