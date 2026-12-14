from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import drop_rls, group_rls_no_delete


class Migration(migrations.Migration):
    dependencies = [("hr", "0001_employee")]
    operations = [
        migrations.RunSQL(group_rls_no_delete("hr", "employee"), reverse_sql=drop_rls("hr", "employee"))
    ]
