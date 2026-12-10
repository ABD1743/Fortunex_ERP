"""Read model for audit.audit_log. The table, its partitions, triggers and policies are created
by raw SQL in migration 0001 (Django cannot express partitioning); rows are written only by
:mod:`fortunex.platform.audit.writer`."""

from __future__ import annotations

from django.db import models

from fortunex.shared_kernel.infrastructure.models import schema_table


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True)  # real PK is (id, occurred_at); fine for reads
    seq = models.BigIntegerField()
    occurred_at = models.DateTimeField()
    chain_key = models.CharField(max_length=60)
    group_id = models.UUIDField(null=True)
    company_id = models.UUIDField(null=True)
    actor_user_id = models.UUIDField(null=True)
    channel = models.CharField(max_length=20)
    action = models.CharField(max_length=30)
    entity_type = models.CharField(max_length=120)
    entity_id = models.CharField(max_length=64)
    changes = models.JSONField()
    correlation_id = models.CharField(max_length=100, null=True)
    ip_address = models.GenericIPAddressField(null=True)
    user_agent = models.CharField(max_length=300, null=True)
    chain_no = models.BigIntegerField(null=True)
    prev_hash = models.CharField(max_length=64, null=True)
    hash = models.CharField(max_length=64, null=True)

    class Meta:
        managed = False
        db_table = schema_table("audit", "audit_log")
        ordering = ["-occurred_at"]

    def __str__(self) -> str:
        return f"{self.occurred_at:%Y-%m-%d %H:%M} {self.action} {self.entity_type}:{self.entity_id}"
