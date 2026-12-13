from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import company_rls, drop_rls


class Migration(migrations.Migration):
    dependencies = [("masters", "0005_company_bank_account")]
    operations = [
        migrations.RunSQL(
            company_rls("core", "company_bank_account"),
            reverse_sql=drop_rls("core", "company_bank_account"),
        )
    ]
