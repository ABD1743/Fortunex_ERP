"""Row-level security for AI Platform Core (AI-native architecture §8.2).

* Company-scoped: settings, policies, runs, drafts, fields.
* Group-scoped: prompts and their versions.
* ``ai.invocation`` is append-only for the API role: it may read and insert rows of its companies
  and has no UPDATE or DELETE policy, so RLS refuses both. The owner role (worker, retention job)
  is exempt.

The worker runs as the owner role, because the queue is cross-company; it writes each run's
company on every row it creates.
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import company_rls, drop_rls, group_rls

COMPANY_TABLES = ("company_setting", "automation_policy", "extraction_run", "draft", "extraction_field")
GROUP_TABLES = ("prompt", "prompt_version")

INVOCATION = """
ALTER TABLE ai.invocation ENABLE ROW LEVEL SECURITY;
CREATE POLICY company_read ON ai.invocation FOR SELECT USING (company_id = ANY (core.fx_company_ids()));
CREATE POLICY company_insert ON ai.invocation FOR INSERT WITH CHECK (company_id = ANY (core.fx_company_ids()));
"""
DROP_INVOCATION = """
DROP POLICY IF EXISTS company_read ON ai.invocation;
DROP POLICY IF EXISTS company_insert ON ai.invocation;
ALTER TABLE ai.invocation DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("ai", "0001_initial")]
    operations = [
        *(migrations.RunSQL(company_rls("ai", t), reverse_sql=drop_rls("ai", t)) for t in COMPANY_TABLES),
        *(migrations.RunSQL(group_rls("ai", t), reverse_sql=drop_rls("ai", t)) for t in GROUP_TABLES),
        migrations.RunSQL(INVOCATION, reverse_sql=DROP_INVOCATION),
    ]
