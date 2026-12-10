"""Row-level security on tenancy tables.

* core.tenant_group — only the current group
* core.company      — only companies of the current group (the API further limits to granted ones)
* core.location     — only locations of companies in app.company_ids
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import company_rls, drop_rls, group_rls

TENANT_GROUP = """
ALTER TABLE core.tenant_group ENABLE ROW LEVEL SECURITY;
CREATE POLICY group_isolation ON core.tenant_group
    USING (id = core.fx_group_id()) WITH CHECK (id = core.fx_group_id());
"""


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0002_initial")]
    operations = [
        migrations.RunSQL(TENANT_GROUP, reverse_sql=drop_rls("core", "tenant_group")),
        migrations.RunSQL(group_rls("core", "company"), reverse_sql=drop_rls("core", "company")),
        migrations.RunSQL(company_rls("core", "location"), reverse_sql=drop_rls("core", "location")),
    ]
