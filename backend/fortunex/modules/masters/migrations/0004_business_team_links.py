"""RLS of team customers, and the foreign key behind ``adm.data_scope.party_id``.

The access module may not depend on a business module, so it stores the party as a plain id; the
masters module, which owns parties, adds the constraint.
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import drop_rls, group_rls

PARTY_FK = """
ALTER TABLE adm.data_scope ADD CONSTRAINT data_scope_party_fk
    FOREIGN KEY (party_id) REFERENCES core.party (id) ON DELETE RESTRICT;
CREATE INDEX data_scope_party_ix ON adm.data_scope (party_id) WHERE party_id IS NOT NULL;
"""
DROP_PARTY_FK = """
DROP INDEX IF EXISTS adm.data_scope_party_ix;
ALTER TABLE adm.data_scope DROP CONSTRAINT IF EXISTS data_scope_party_fk;
"""


class Migration(migrations.Migration):
    dependencies = [("masters", "0003_businessteamcustomer"), ("access", "0002_row_level_security")]
    operations = [
        migrations.RunSQL(
            group_rls("core", "business_team_customer"),
            reverse_sql=drop_rls("core", "business_team_customer"),
        ),
        migrations.RunSQL(PARTY_FK, reverse_sql=DROP_PARTY_FK),
    ]
