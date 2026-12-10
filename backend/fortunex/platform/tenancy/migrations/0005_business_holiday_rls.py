"""Row-level security on core.business_holiday: rows of the current tenant group only."""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import drop_rls, group_rls


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0004_business_holiday")]
    operations = [
        migrations.RunSQL(
            group_rls("core", "business_holiday"), reverse_sql=drop_rls("core", "business_holiday")
        ),
    ]
