"""Row-level security of roles, scopes and teams, and the trigger that records manual SQL.

* ``adm.permission`` is global and read-only for the API role.
* Grants, extra scopes, delegations and team memberships have no DELETE policy: they are ended,
  never removed.
* ``adm.log_direct_change`` is the safety net of the audit trail (database architecture §3.4). The
  application writes its own audit rows and names its connections ``fortunex-…``. A change from any
  other connection (psql, pgAdmin, a script) is recorded as DIRECT_SQL_CHANGE with the database
  login that made it.
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import drop_rls, group_rls, group_rls_no_delete

GROUP_TABLES = (("adm", "role"), ("adm", "role_permission"), ("adm", "role_conflict"), ("core", "business_team"))
HISTORY_TABLES = (
    ("adm", "user_role"),
    ("adm", "data_scope"),
    ("adm", "delegation"),
    ("core", "business_team_member"),
)
PERMISSION = """
ALTER TABLE adm.permission ENABLE ROW LEVEL SECURITY;
CREATE POLICY permission_read ON adm.permission FOR SELECT USING (true);
"""
DROP_PERMISSION = """
DROP POLICY IF EXISTS permission_read ON adm.permission;
ALTER TABLE adm.permission DISABLE ROW LEVEL SECURITY;
"""

#: table → the name its audit rows carry (the Django model label)
WATCHED = {
    "user_role": "access.userrole",
    "role_permission": "access.rolepermission",
    "data_scope": "access.datascope",
    "user_company_access": "identity.usercompanyaccess",
}
FUNCTION = """
CREATE OR REPLACE FUNCTION adm.log_direct_change() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_old jsonb := CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END;
    v_new jsonb := CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END;
    v_row jsonb := coalesce(v_new, v_old);
    v_company uuid := (v_row ->> 'company_id')::uuid;
    v_group uuid := (v_row ->> 'group_id')::uuid;
BEGIN
    IF current_setting('application_name', true) LIKE 'fortunex%' THEN
        RETURN NULL;  -- the application audits its own changes
    END IF;
    INSERT INTO audit.audit_log
        (id, chain_key, group_id, company_id, channel, action, entity_type, entity_id, changes)
    VALUES (
        gen_random_uuid(),
        CASE WHEN v_company IS NOT NULL THEN 'company:' || v_company
             WHEN v_group IS NOT NULL THEN 'group:' || v_group
             ELSE 'system' END,
        v_group, v_company, 'sql', 'DIRECT_SQL_CHANGE', TG_ARGV[0], v_row ->> 'id',
        jsonb_build_object(
            'operation', TG_OP, 'database_user', session_user::text,
            'application', current_setting('application_name', true), 'before', v_old, 'after', v_new)
    );
    RETURN NULL;
END;
$$;
"""
DROP_FUNCTION = "DROP FUNCTION IF EXISTS adm.log_direct_change();"


def _trigger(table, label):
    return migrations.RunSQL(
        f"CREATE TRIGGER {table}_direct_change AFTER INSERT OR UPDATE OR DELETE ON adm.{table} "
        f"FOR EACH ROW EXECUTE FUNCTION adm.log_direct_change('{label}');",
        reverse_sql=f"DROP TRIGGER IF EXISTS {table}_direct_change ON adm.{table};",
    )


class Migration(migrations.Migration):
    dependencies = [
        ("access", "0001_initial"),
        ("identity", "0002_initial"),
        ("audit", "0001_audit_log"),
    ]
    operations = [
        migrations.RunSQL(PERMISSION, reverse_sql=DROP_PERMISSION),
        *(migrations.RunSQL(group_rls(s, t), reverse_sql=drop_rls(s, t)) for s, t in GROUP_TABLES),
        *(migrations.RunSQL(group_rls_no_delete(s, t), reverse_sql=drop_rls(s, t)) for s, t in HISTORY_TABLES),
        migrations.RunSQL(FUNCTION, reverse_sql=DROP_FUNCTION),
        *(_trigger(table, label) for table, label in WATCHED.items()),
    ]
