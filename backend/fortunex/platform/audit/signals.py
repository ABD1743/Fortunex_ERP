"""Automatic audit of every model built on the shared-kernel BaseModel.

* create  → full snapshot ("after")
* update  → only changed fields ({"field": [old, new]}); bookkeeping columns are ignored
* soft delete / restore → recorded as such
* delete  → snapshot of the removed row ("before")

Fields listed in ``Model.audit_masked_fields`` are recorded as changed but never with values.
Bulk operations (``QuerySet.update``/``bulk_create``) bypass signals by design; application
services that use them must call :func:`fortunex.platform.audit.writer.record` themselves.
"""

from __future__ import annotations

from typing import Any, TypeGuard

from django.db.models import Model
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from fortunex.platform.audit import writer
from fortunex.platform.audit.writer import AuditAction
from fortunex.shared_kernel.infrastructure.models import BaseModel

# Bookkeeping columns, keyed by attname (FK columns end in _id).
IGNORED_FIELDS = frozenset({"updated_at", "updated_by_id", "row_version", "last_login", "password"})


def _snapshot(instance: BaseModel) -> dict[str, Any]:
    return {
        f.attname: getattr(instance, f.attname)
        for f in instance._meta.concrete_fields
        if f.attname not in IGNORED_FIELDS
    }


def _mask(values: dict[str, Any], masked: frozenset[str]) -> dict[str, Any]:
    return {k: (writer.MASK if k in masked else v) for k, v in values.items()}


def _scope(instance: BaseModel) -> tuple[Any, Any]:
    company_id = getattr(instance, "company_id", None)
    if company_id is None and instance._meta.label_lower == "tenancy.company":
        company_id = instance.pk
    return company_id, getattr(instance, "group_id", None)


def _enabled(instance: Model) -> TypeGuard[BaseModel]:
    return isinstance(instance, BaseModel) and type(instance).audit_enabled


@receiver(post_save, dispatch_uid="fortunex.audit.post_save")
def audit_save(sender: type[Model], instance: Model, created: bool, raw: bool = False, **kwargs: Any) -> None:
    if raw or not _enabled(instance):
        return
    masked = type(instance).audit_masked_fields
    after = _snapshot(instance)
    company_id, group_id = _scope(instance)

    if created:
        action, changes = AuditAction.CREATE, {"after": _mask(after, masked)}
    else:
        before = {k: v for k, v in (instance._loaded_values or {}).items() if k not in IGNORED_FIELDS}
        diff = {
            k: (["***", "***"] if k in masked else [before.get(k), v])
            for k, v in after.items()
            if k in before and before.get(k) != v
        }
        if not diff:
            return
        action = AuditAction.UPDATE
        if "is_deleted" in diff:
            action = AuditAction.SOFT_DELETE if after.get("is_deleted") else AuditAction.RESTORE
        changes = {"changed": diff}

    writer.record(
        action=action,
        entity_type=instance._meta.label_lower,
        entity_id=str(instance.pk),
        changes=changes,
        company_id=company_id,
        group_id=group_id,
        using=kwargs.get("using") or "default",
    )
    # Next save of this same instance diffs against what is now stored.
    instance._loaded_values = {
        f.attname: getattr(instance, f.attname) for f in instance._meta.concrete_fields
    }


@receiver(post_delete, dispatch_uid="fortunex.audit.post_delete")
def audit_delete(sender: type[Model], instance: Model, **kwargs: Any) -> None:
    if not _enabled(instance):
        return
    company_id, group_id = _scope(instance)
    writer.record(
        action=AuditAction.DELETE,
        entity_type=instance._meta.label_lower,
        entity_id=str(instance.pk),
        changes={"before": _mask(_snapshot(instance), type(instance).audit_masked_fields)},
        company_id=company_id,
        group_id=group_id,
        using=kwargs.get("using") or "default",
    )
