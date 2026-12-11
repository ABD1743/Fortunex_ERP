"""Row-level security for master data, and the ISO reference data.

* Group-scoped: parties and everything that hangs off them, seasons, exchange rates.
* ``core.country`` is global and read-only for the application role (SELECT policy only).
* ``core.currency`` is global: the application role reads it and may update it (an
  administrator switches currencies on); it never inserts or deletes rows.

Countries (ISO 3166-1) and currencies (ISO 4217) are seeded here, so every database has them.
"""

from typing import Any

from django.db import migrations

from fortunex.modules.masters.domain.countries import COUNTRIES
from fortunex.modules.masters.domain.currencies import CURRENCIES
from fortunex.shared_kernel.infrastructure.rls import drop_rls, group_rls

GROUP_TABLES = (
    "party",
    "party_role",
    "party_company",
    "party_address",
    "party_contact",
    "factory_profile",
    "factory_certification",
    "supplier_profile",
    "season",
    "exchange_rate",
)

GLOBAL_SQL = """
    ALTER TABLE core.country ENABLE ROW LEVEL SECURITY;
    CREATE POLICY country_read ON core.country FOR SELECT USING (true);
    ALTER TABLE core.currency ENABLE ROW LEVEL SECURITY;
    CREATE POLICY currency_read ON core.currency FOR SELECT USING (true);
    CREATE POLICY currency_update ON core.currency FOR UPDATE USING (true) WITH CHECK (true);
"""
DROP_GLOBAL_SQL = """
    DROP POLICY IF EXISTS country_read ON core.country;
    ALTER TABLE core.country DISABLE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS currency_read ON core.currency;
    DROP POLICY IF EXISTS currency_update ON core.currency;
    ALTER TABLE core.currency DISABLE ROW LEVEL SECURITY;
"""


def seed(apps: Any, schema_editor: Any) -> None:
    Country = apps.get_model("masters", "Country")
    Currency = apps.get_model("masters", "Currency")
    have = set(Country.objects.values_list("code", flat=True))
    Country.objects.bulk_create([Country(code=c, name=n) for c, n in COUNTRIES if c not in have])
    have = set(Currency.objects.values_list("code", flat=True))
    Currency.objects.bulk_create(
        [
            Currency(code=c, name=n, symbol=sym, minor_units=mu, is_active=active)
            for c, n, sym, mu, active in CURRENCIES
            if c not in have
        ]
    )


def unseed(apps: Any, schema_editor: Any) -> None:
    apps.get_model("masters", "Currency").objects.all().delete()
    apps.get_model("masters", "Country").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("masters", "0001_initial")]
    operations = [
        *(migrations.RunSQL(group_rls("core", t), reverse_sql=drop_rls("core", t)) for t in GROUP_TABLES),
        migrations.RunSQL(GLOBAL_SQL, reverse_sql=DROP_GLOBAL_SQL),
        migrations.RunPython(seed, unseed),
    ]
