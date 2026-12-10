"""Row-level security for the approval engine and the append-only guard on its timeline.

* Policies and their steps are group configuration → group RLS.
* Requests, steps, approvers and actions belong to the company of the approved document →
  company RLS.
* core.approval_action refuses UPDATE and DELETE for every role, so the approval timeline cannot
  be rewritten after the fact (the owner can only bypass it by dropping the trigger, which is a
  migration and therefore reviewed).
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import company_rls, drop_rls, group_rls

GROUP_TABLES = ("approval_policy", "approval_policy_step")
COMPANY_TABLES = ("approval_request", "approval_step", "approval_step_approver", "approval_action")

APPEND_ONLY = """
CREATE OR REPLACE FUNCTION core.approval_action_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'core.approval_action is append-only (% refused)', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;
CREATE TRIGGER approval_action_append_only
    BEFORE UPDATE OR DELETE ON core.approval_action
    FOR EACH ROW EXECUTE FUNCTION core.approval_action_append_only();
"""
DROP_APPEND_ONLY = """
DROP TRIGGER IF EXISTS approval_action_append_only ON core.approval_action;
DROP FUNCTION IF EXISTS core.approval_action_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("approvals", "0001_initial")]
    operations = [
        *(
            migrations.RunSQL(group_rls("core", t), reverse_sql=drop_rls("core", t))
            for t in GROUP_TABLES
        ),
        *(
            migrations.RunSQL(company_rls("core", t), reverse_sql=drop_rls("core", t))
            for t in COMPANY_TABLES
        ),
        migrations.RunSQL(APPEND_ONLY, reverse_sql=DROP_APPEND_ONLY),
    ]
