import pytest
from django.db import DatabaseError, connection, transaction

from fortunex.platform.audit.models import AuditLog
from fortunex.shared_kernel.application.context import RequestContext, use_context

pytestmark = pytest.mark.postgres


def seal():
    with connection.cursor() as c:
        c.execute("SELECT audit.seal(1000)")
        return c.fetchone()[0]


def verify(chain_key):
    with connection.cursor() as c:
        c.execute("SELECT audit.verify_chain(%s)", [chain_key])
        return c.fetchone()[0]


def test_create_and_update_are_audited_with_diff(tenant):
    loc = tenant["loc_fx"]
    with use_context(RequestContext(correlation_id="corr-audit-1", user_id=tenant["user"].id)):
        loc.name = "Hong Kong office"
        loc.save()
    rows = AuditLog.objects.filter(entity_type="tenancy.location", entity_id=str(loc.id)).order_by("seq")
    assert [r.action for r in rows] == ["CREATE", "UPDATE"]
    update = rows[1]
    assert update.changes == {"changed": {"name": ["HK office", "Hong Kong office"]}}
    assert update.company_id == tenant["fx"].id
    assert update.actor_user_id == tenant["user"].id
    assert update.correlation_id == "corr-audit-1"


def test_chain_seals_and_verifies(tenant):
    assert seal() > 0
    assert verify(f"company:{tenant['fx'].id}") is None


def test_audit_rows_cannot_be_changed_or_deleted(tenant):
    seal()
    for sql in (
        "UPDATE audit.audit_log SET action = 'X'",
        "DELETE FROM audit.audit_log",
        "TRUNCATE audit.audit_log",
    ):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
            c.execute(sql)


def test_tampering_is_detected(tenant):
    seal()
    key = f"company:{tenant['fx'].id}"
    with transaction.atomic(), connection.cursor() as c:
        c.execute(
            "ALTER TABLE audit.audit_log DISABLE TRIGGER audit_log_guard_row"
        )  # what an attacker with DDL would do
        c.execute(
            "UPDATE audit.audit_log SET changes = '{}'::jsonb WHERE chain_key = %s AND chain_no = 1", [key]
        )
        c.execute("ALTER TABLE audit.audit_log ENABLE TRIGGER audit_log_guard_row")
        assert verify(key) == 1
        transaction.set_rollback(True)
