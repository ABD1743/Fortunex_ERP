"""Abstract base models implementing the standard column sets of the database design (§7.2).

[B]  BaseModel          id (UUIDv7), created/updated at/by, row_version (optimistic lock)
[G]  GroupScopedModel   + group_id              → group-level row-level security
[C]  CompanyScopedModel + company_id            → company-level row-level security
[SD] SoftDeleteModel    is_deleted, deleted_at, deleted_by
[AI] AIProvenanceMixin  ai_generated, ai_confidence, ai_reviewed_by/at, ai_draft_id (08 §8.1)

Every concrete model must also set ``db_table`` to its module schema, e.g. ``'core"."location'``
(helper: :func:`schema_table`).
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import ConcurrencyConflict
from fortunex.shared_kernel.domain.ids import new_id


def schema_table(schema: str, table: str) -> str:
    """Return a ``db_table`` value that places the table in a PostgreSQL schema."""
    return f'{schema}"."{table}'


def _actor_id() -> Any:
    ctx = current_context()
    return ctx.user_id if ctx else None


class BaseModel(models.Model):
    id = models.UUIDField(primary_key=True, default=new_id, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
        db_column="created_by",
    )
    updated_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
        db_column="updated_by",
    )
    row_version = models.PositiveIntegerField(default=1, editable=False)

    #: Field names whose values are never written to the audit log (e.g. encrypted bank numbers).
    audit_masked_fields: ClassVar[frozenset[str]] = frozenset()
    #: Set False for high-volume technical tables that are audited another way.
    audit_enabled: ClassVar[bool] = True

    class Meta:
        abstract = True

    # Snapshot of the values loaded from the database, used for audit diffs.
    _loaded_values: dict[str, Any] | None = None

    @classmethod
    def from_db(cls, db: Any, field_names: Any, values: Any) -> BaseModel:
        instance = super().from_db(db, field_names, values)
        instance._loaded_values = dict(zip(field_names, values, strict=True))
        return instance

    def save(self, *args: Any, **kwargs: Any) -> None:
        actor = _actor_id()
        now = timezone.now()
        update_fields = kwargs.get("update_fields")
        if self._state.adding:
            if self.created_by_id is None:
                self.created_by_id = actor
            self.updated_by_id = self.updated_by_id or actor
            self.created_at = self.created_at or now
            self.updated_at = now
            super().save(*args, **kwargs)
            return

        # Optimistic locking: the row must still carry the version this instance was read with.
        expected = self.row_version
        with transaction.atomic(using=kwargs.get("using")):
            current = (
                type(self)
                ._base_manager.using(kwargs.get("using"))
                .select_for_update()
                .filter(pk=self.pk)
                .values_list("row_version", flat=True)
                .first()
            )
            if current is None or current != expected:
                raise ConcurrencyConflict()
            self.row_version = expected + 1
            self.updated_at = now
            self.updated_by_id = actor
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "row_version", "updated_at", "updated_by"}
            super().save(*args, **kwargs)


class GroupScopedModel(BaseModel):
    group = models.ForeignKey(
        "tenancy.TenantGroup", on_delete=models.PROTECT, related_name="+", db_column="group_id"
    )

    class Meta:
        abstract = True


class CompanyScopedModel(BaseModel):
    company = models.ForeignKey(
        "tenancy.Company", on_delete=models.PROTECT, related_name="+", db_column="company_id"
    )

    class Meta:
        abstract = True


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self) -> SoftDeleteQuerySet:
        return self.filter(is_deleted=False)


class SoftDeleteModel(models.Model):
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="deleted_by",
    )

    objects = SoftDeleteQuerySet.as_manager()

    class Meta:
        abstract = True

    def soft_delete(self) -> None:
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by_id = _actor_id()
        self.save()


class AIProvenanceMixin(models.Model):
    """[AI] provenance column set (AI-native architecture §8.1) for records AI may create or fill.

    ``ai_generated`` is true when the record, or the AI-filled part named by the owning model,
    came from an AI draft. ``ai_confidence`` is the confidence at acceptance (0–100). The reviewer
    columns say who accepted it; both are empty for records not reviewed yet or not AI-generated.
    """

    ai_generated = models.BooleanField(default=False)
    ai_confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    ai_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="ai_reviewed_by",
    )
    ai_reviewed_at = models.DateTimeField(null=True, blank=True)
    ai_draft_id = models.UUIDField(null=True, blank=True, help_text="ai.draft the record came from")

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ai_generated=True)
                | models.Q(
                    ai_confidence__isnull=True,
                    ai_reviewed_by__isnull=True,
                    ai_reviewed_at__isnull=True,
                    ai_draft_id__isnull=True,
                ),
                name="%(app_label)s_%(class)s_ai_unset_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(ai_reviewed_by__isnull=True, ai_reviewed_at__isnull=True)
                | models.Q(ai_reviewed_by__isnull=False, ai_reviewed_at__isnull=False),
                name="%(app_label)s_%(class)s_ai_review_chk",
            ),
            models.CheckConstraint(
                condition=models.Q(ai_confidence__isnull=True)
                | models.Q(ai_confidence__gte=0, ai_confidence__lte=100),
                name="%(app_label)s_%(class)s_ai_conf_chk",
            ),
        ]
