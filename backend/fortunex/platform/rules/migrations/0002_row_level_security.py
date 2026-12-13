"""Row-level security for ``core.rule_setting`` (company-scoped)."""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import company_rls, drop_rls


class Migration(migrations.Migration):
    dependencies = [("rules", "0001_initial")]
    operations = [migrations.RunSQL(company_rls("core", "rule_setting"), reverse_sql=drop_rls("core", "rule_setting"))]
