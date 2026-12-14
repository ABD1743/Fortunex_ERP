"""AI Platform Core tables (schema ``ai``, database design §7.19, AI-native architecture §8.2).

* ``ai.company_setting``    kill switch and monthly budget per company.
* ``ai.automation_policy``  autonomy level and confidence thresholds per company × document type.
* ``ai.prompt``             prompt keys (group).
* ``ai.prompt_version``     versioned prompt texts with their output schema and approval (group).
* ``ai.extraction_run``     one classify-and-extract pass over a document version; also the queue.
* ``ai.draft``              one proposed record, its review, approval and saved result.
* ``ai.extraction_field``   one row per leaf field of a draft: value, evidence, confidence, correction.
* ``ai.invocation``         every model call: tokens, cost, latency, outcome, hashes (no text).

Drafts, policies, settings and prompts are audited. Runs, fields and invocations are operational
records with their own history (status, attempts, timestamps), so they are not.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from fortunex.platform.ai.domain.rules import (
    COMMITTED_DRAFT_STATUSES,
    DEFAULT_AMBER,
    DEFAULT_GREEN,
    AutonomyLevel,
    Band,
    DraftStatus,
    Engine,
    InvocationOutcome,
    PromptStatus,
    RunStatus,
    TypeSource,
)
from fortunex.shared_kernel.infrastructure.models import (
    BaseModel,
    CompanyScopedModel,
    GroupScopedModel,
    schema_table,
)
from fortunex.shared_kernel.infrastructure.scoping import ScopeColumns

DOC_TYPE_SQL = r"^[A-Z][A-Z0-9_]{1,39}$"
PROMPT_KEY_SQL = r"^[a-z][a-z0-9_]*(\.[A-Za-z0-9_]+)+$"
SHA256_SQL = r"^[0-9a-f]{64}$"


def _choices(enum: type) -> list[tuple[str, str]]:
    return [(m.value, m.value.replace("_", " ").capitalize()) for m in enum]  # type: ignore[attr-defined]


def _in(field: str, enum: type) -> Q:
    return Q(**{f"{field}__in": [m.value for m in enum]})  # type: ignore[attr-defined]


RUN_STATUS_CHOICES = _choices(RunStatus)
ENGINE_CHOICES = _choices(Engine)
TYPE_SOURCE_CHOICES = _choices(TypeSource)
DRAFT_STATUS_CHOICES = _choices(DraftStatus)
BAND_CHOICES = _choices(Band)
LEVEL_CHOICES = [(AutonomyLevel.L0.value, "L0 — off"), (AutonomyLevel.L2.value, "L2 — draft for review")]
PROMPT_STATUS_CHOICES = _choices(PromptStatus)
INVOCATION_OUTCOME_CHOICES = _choices(InvocationOutcome)


def _pct(field: str) -> Q:
    return Q(**{f"{field}__isnull": True}) | Q(**{f"{field}__gte": 0, f"{field}__lte": 100})


class CompanySetting(CompanyScopedModel):
    ai_enabled = models.BooleanField(default=True, help_text="Kill switch: off stops every AI step at once")
    monthly_budget_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = schema_table("ai", "company_setting")
        constraints = [
            models.UniqueConstraint(fields=["company"], name="ai_company_setting_uq"),
            models.CheckConstraint(
                condition=Q(monthly_budget_usd__isnull=True) | Q(monthly_budget_usd__gte=0),
                name="ai_company_setting_budget_chk",
            ),
        ]


class AutomationPolicy(CompanyScopedModel):
    doc_type = models.CharField(max_length=40)
    level = models.CharField(max_length=2, choices=LEVEL_CHOICES, default=AutonomyLevel.L2.value)
    green_threshold = models.PositiveSmallIntegerField(default=DEFAULT_GREEN)
    amber_threshold = models.PositiveSmallIntegerField(default=DEFAULT_AMBER)
    note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = schema_table("ai", "automation_policy")
        ordering = ("doc_type",)
        constraints = [
            models.UniqueConstraint(fields=["company", "doc_type"], name="ai_policy_uq"),
            models.CheckConstraint(condition=Q(doc_type__regex=DOC_TYPE_SQL), name="ai_policy_doc_type_chk"),
            # L3 (auto-post) does not exist in this table on purpose: AI never commits (ADR-0002).
            models.CheckConstraint(condition=_in("level", AutonomyLevel), name="ai_policy_level_chk"),
            models.CheckConstraint(
                condition=Q(amber_threshold__gte=1, green_threshold__lte=100)
                & Q(amber_threshold__lt=models.F("green_threshold")),
                name="ai_policy_thresholds_chk",
            ),
        ]


class Prompt(GroupScopedModel):
    key = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True, default="")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = schema_table("ai", "prompt")
        ordering = ("key",)
        constraints = [
            models.UniqueConstraint(fields=["group", "key"], name="ai_prompt_key_uq"),
            models.CheckConstraint(condition=Q(key__regex=PROMPT_KEY_SQL), name="ai_prompt_key_chk"),
        ]

    def __str__(self) -> str:
        return self.key


class PromptVersion(GroupScopedModel):
    prompt = models.ForeignKey(Prompt, on_delete=models.PROTECT, related_name="versions")
    version_no = models.PositiveIntegerField()
    template = models.TextField()
    output_schema = models.JSONField()
    schema_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=PROMPT_STATUS_CHOICES, default=PromptStatus.DRAFT.value)
    eval_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = schema_table("ai", "prompt_version")
        ordering = ("prompt", "-version_no")
        constraints = [
            models.UniqueConstraint(fields=["prompt", "version_no"], name="ai_prompt_version_no_uq"),
            models.UniqueConstraint(
                fields=["prompt"],
                condition=Q(status=PromptStatus.APPROVED.value),
                name="ai_prompt_one_approved_uq",
            ),
            models.CheckConstraint(
                condition=_in("status", PromptStatus), name="ai_prompt_version_status_chk"
            ),
            models.CheckConstraint(
                condition=Q(schema_hash__regex=SHA256_SQL), name="ai_prompt_version_hash_chk"
            ),
            models.CheckConstraint(
                condition=~Q(status=PromptStatus.APPROVED.value) | Q(approved_at__isnull=False),
                name="ai_prompt_version_approved_chk",
            ),
            models.CheckConstraint(condition=_pct("eval_score"), name="ai_prompt_version_score_chk"),
        ]


class ExtractionRun(CompanyScopedModel):
    audit_enabled = False
    scope_columns = ScopeColumns().through("document")

    document = models.ForeignKey(
        "documents.Document", on_delete=models.PROTECT, related_name="+", db_column="document_id"
    )
    version = models.ForeignKey(
        "documents.DocumentVersion", on_delete=models.PROTECT, related_name="+", db_column="version_id"
    )
    trigger = models.CharField(max_length=10, default="INTAKE", help_text="INTAKE or USER")
    status = models.CharField(max_length=10, choices=RUN_STATUS_CHOICES, default=RunStatus.QUEUED.value)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # Classification Engine
    doc_type = models.CharField(max_length=40, blank=True, default="")
    type_source = models.CharField(max_length=10, choices=TYPE_SOURCE_CHOICES, blank=True, default="")
    classification_confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    classification = models.JSONField(default=dict, blank=True)
    # Extraction Engine
    engine = models.CharField(max_length=12, choices=ENGINE_CHOICES, blank=True, default="")
    reader = models.CharField(max_length=40, blank=True, default="")
    buyer_format = models.CharField(max_length=40, blank=True, default="")
    schema_name = models.CharField(max_length=40, blank=True, default="")
    prompt_version = models.ForeignKey(
        PromptVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    model = models.CharField(max_length=80, blank=True, default="")
    checks = models.JSONField(default=list, blank=True, help_text="File-level reader checks")
    record_count = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=40, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        db_table = schema_table("ai", "extraction_run")
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(condition=_in("status", RunStatus), name="ai_run_status_chk"),
            models.CheckConstraint(condition=Q(trigger__in=["INTAKE", "USER"]), name="ai_run_trigger_chk"),
            models.CheckConstraint(condition=Q(engine="") | _in("engine", Engine), name="ai_run_engine_chk"),
            models.CheckConstraint(
                condition=Q(type_source="") | _in("type_source", TypeSource), name="ai_run_type_source_chk"
            ),
            models.CheckConstraint(condition=_pct("classification_confidence"), name="ai_run_confidence_chk"),
            # one open run per version: a re-run waits for the running one
            models.UniqueConstraint(
                fields=["version"],
                condition=Q(status__in=[RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
                name="ai_run_one_open_uq",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="ai_run_queue_ix"),
            models.Index(fields=["company", "-created_at"], name="ai_run_list_ix"),
            models.Index(fields=["version", "-created_at"], name="ai_run_version_ix"),
        ]


class Draft(CompanyScopedModel):
    run = models.ForeignKey(ExtractionRun, on_delete=models.PROTECT, related_name="drafts")
    document = models.ForeignKey(
        "documents.Document", on_delete=models.PROTECT, related_name="+", db_column="document_id"
    )
    version = models.ForeignKey(
        "documents.DocumentVersion", on_delete=models.PROTECT, related_name="+", db_column="version_id"
    )
    record_no = models.PositiveSmallIntegerField(help_text="Position of the record in the file, from 1")
    doc_type = models.CharField(max_length=40)
    schema_name = models.CharField(max_length=40)
    engine = models.CharField(max_length=12, choices=ENGINE_CHOICES)
    reader = models.CharField(max_length=40, blank=True, default="")
    reference = models.CharField(max_length=60, help_text="PO number or other business key")
    dedupe_key = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="Buyer and PO number, normalised: one order, one key",
    )
    title = models.CharField(max_length=200)
    extracted_payload = models.JSONField(help_text="As the engine produced it; never changed")
    payload = models.JSONField(help_text="Current payload, with reviewers' corrections")
    reader_checks = models.JSONField(default=list, blank=True)
    validation_issues = models.JSONField(default=list, blank=True)
    rule_results = models.JSONField(default=list, blank=True)
    matches = models.JSONField(default=dict, blank=True, help_text="Master-data matches by field path")
    blocking = models.BooleanField(default=False, help_text="An error-level issue or rule result is open")
    classification_confidence = models.DecimalField(max_digits=5, decimal_places=2)
    confidence = models.DecimalField(max_digits=5, decimal_places=2)
    band = models.CharField(max_length=5, choices=BAND_CHOICES)
    status = models.CharField(
        max_length=20, choices=DRAFT_STATUS_CHOICES, default=DraftStatus.READY_FOR_REVIEW.value
    )
    correction_count = models.PositiveIntegerField(default=0)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    approval_request_id = models.UUIDField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    target_subject_type = models.CharField(max_length=60, blank=True, default="")
    saved_subject_id = models.UUIDField(null=True, blank=True)
    saved_ref = models.CharField(max_length=60, blank=True, default="")
    saved_path = models.CharField(max_length=300, blank=True, default="")
    status_reason = models.CharField(max_length=500, blank=True, default="")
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
        null=True, blank=True, help_text="core.party, when the buyer is matched exactly; FK added by masters"
    )

    #: AI creates drafts, so the person behind one is who uploaded the document.
    scope_columns = ScopeColumns(owners=("document__created_by_id",))

    class Meta:
        db_table = schema_table("ai", "draft")
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=["run", "record_no"], name="ai_draft_record_uq"),
            # One order, one record: a PO that waits for approval or is saved cannot be sent again.
            models.UniqueConstraint(
                fields=["company", "dedupe_key"],
                condition=Q(status__in=sorted(s.value for s in COMMITTED_DRAFT_STATUSES)) & ~Q(dedupe_key=""),
                name="ai_draft_order_uq",
            ),
            models.CheckConstraint(condition=_in("status", DraftStatus), name="ai_draft_status_chk"),
            models.CheckConstraint(condition=_in("band", Band), name="ai_draft_band_chk"),
            models.CheckConstraint(condition=_in("engine", Engine), name="ai_draft_engine_chk"),
            models.CheckConstraint(condition=_pct("confidence"), name="ai_draft_confidence_chk"),
            models.CheckConstraint(
                condition=_pct("classification_confidence"), name="ai_draft_class_confidence_chk"
            ),
            models.CheckConstraint(condition=Q(record_no__gte=1), name="ai_draft_record_no_chk"),
            # saved only through a target, and a saved draft names what it became
            models.CheckConstraint(
                condition=~Q(status=DraftStatus.SAVED.value)
                | (
                    Q(saved_subject_id__isnull=False)
                    & ~Q(target_subject_type="")
                    & Q(decided_at__isnull=False)
                ),
                name="ai_draft_saved_chk",
            ),
            models.CheckConstraint(
                condition=~Q(status=DraftStatus.PENDING_APPROVAL.value)
                | (Q(approval_request_id__isnull=False) & Q(submitted_by__isnull=False)),
                name="ai_draft_pending_chk",
            ),
            models.CheckConstraint(
                condition=~Q(status=DraftStatus.REJECTED.value) | ~Q(status_reason=""),
                name="ai_draft_rejected_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "status", "-created_at"], name="ai_draft_inbox_ix"),
            models.Index(fields=["document", "status"], name="ai_draft_document_ix"),
            models.Index(fields=["company", "doc_type", "reference"], name="ai_draft_reference_ix"),
            models.Index(fields=["company", "dedupe_key"], name="ai_draft_dedupe_ix"),
            models.Index(fields=["company", "business_team", "-created_at"], name="ai_draft_team_ix"),
            models.Index(
                fields=["customer_party_id"],
                name="ai_draft_customer_ix",
                condition=Q(customer_party_id__isnull=False),
            ),
        ]

    def __str__(self) -> str:
        return self.title


class ExtractionField(CompanyScopedModel):
    audit_enabled = False  # the draft's audit entries record corrections

    draft = models.ForeignKey(Draft, on_delete=models.CASCADE, related_name="fields")
    path = models.CharField(max_length=120)
    label = models.CharField(max_length=120)
    position = models.PositiveIntegerField(default=0)
    required = models.BooleanField(default=False)
    extracted_value = models.JSONField(null=True, blank=True)
    value = models.JSONField(null=True, blank=True)
    support = models.PositiveSmallIntegerField()
    match_score = models.PositiveSmallIntegerField(null=True, blank=True)
    rule_cap = models.PositiveSmallIntegerField(default=100)
    confidence = models.PositiveSmallIntegerField()
    locator = models.JSONField(null=True, blank=True)
    corrected = models.BooleanField(default=False)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    corrected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("ai", "extraction_field")
        ordering = ("draft", "position")
        constraints = [
            models.UniqueConstraint(fields=["draft", "path"], name="ai_field_path_uq"),
            models.CheckConstraint(
                condition=Q(support__lte=100) & Q(rule_cap__lte=100) & Q(confidence__lte=100),
                name="ai_field_scores_chk",
            ),
            models.CheckConstraint(
                condition=Q(match_score__isnull=True) | Q(match_score__lte=100), name="ai_field_match_chk"
            ),
            models.CheckConstraint(
                condition=Q(corrected=False)
                | (Q(corrected_by__isnull=False) & Q(corrected_at__isnull=False)),
                name="ai_field_corrected_chk",
            ),
        ]


class Invocation(BaseModel):
    """One model call. Kept as numbers and hashes only: the document text stays in intake's
    storage, under RLS and retention. Rows are never updated."""

    audit_enabled = False

    company = models.ForeignKey(
        "tenancy.Company", on_delete=models.PROTECT, related_name="+", db_column="company_id"
    )
    run = models.ForeignKey(ExtractionRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    task = models.CharField(max_length=40)
    prompt_version = models.ForeignKey(
        PromptVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=80)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    outcome = models.CharField(max_length=15, choices=INVOCATION_OUTCOME_CHOICES)
    error_code = models.CharField(max_length=40, blank=True, default="")
    input_sha256 = models.CharField(max_length=64)
    output_sha256 = models.CharField(max_length=64, blank=True, default="")
    user_id = models.UUIDField(null=True, blank=True, help_text="Person whose action caused the call")

    class Meta:
        db_table = schema_table("ai", "invocation")
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=_in("outcome", InvocationOutcome), name="ai_invocation_outcome_chk"
            ),
            models.CheckConstraint(
                condition=Q(input_sha256__regex=SHA256_SQL), name="ai_invocation_hash_chk"
            ),
            models.CheckConstraint(condition=Q(cost_usd__gte=0), name="ai_invocation_cost_chk"),
        ]
        indexes = [models.Index(fields=["company", "-created_at"], name="ai_invocation_company_ix")]
