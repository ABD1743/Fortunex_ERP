"""Create the module schemas and the functions every row-level security policy uses.

Schemas follow the database design (§3): one per module. Business-module schemas are created
here as well so that migrations of later modules never depend on ordering tricks.
"""

from django.db import migrations

SCHEMAS = ["core", "adm", "audit", "pd", "mer", "src", "qa", "com", "fin", "hr", "rpt", "ai", "doc", "mig"]

FORWARD = (
    "".join(f"CREATE SCHEMA IF NOT EXISTS {s};\n" for s in SCHEMAS)
    + """
CREATE OR REPLACE FUNCTION core.fx_group_id() RETURNS uuid
    LANGUAGE sql STABLE PARALLEL SAFE AS
$$ SELECT NULLIF(current_setting('app.group_id', true), '')::uuid $$;

CREATE OR REPLACE FUNCTION core.fx_company_ids() RETURNS uuid[]
    LANGUAGE sql STABLE PARALLEL SAFE AS
$$ SELECT COALESCE(NULLIF(current_setting('app.company_ids', true), '')::uuid[], '{}'::uuid[]) $$;

CREATE OR REPLACE FUNCTION core.fx_user_id() RETURNS uuid
    LANGUAGE sql STABLE PARALLEL SAFE AS
$$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;
"""
)

REVERSE = """
DROP FUNCTION IF EXISTS core.fx_user_id();
DROP FUNCTION IF EXISTS core.fx_company_ids();
DROP FUNCTION IF EXISTS core.fx_group_id();
"""  # schemas are intentionally kept: dropping them would destroy data


class Migration(migrations.Migration):
    initial = True
    dependencies: list[tuple[str, str]] = []
    operations = [migrations.RunSQL(FORWARD, reverse_sql=REVERSE)]
