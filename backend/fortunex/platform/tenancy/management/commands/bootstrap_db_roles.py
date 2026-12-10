"""Create the API login role ``fx_app`` and grant it least privilege. Idempotent.

Runs as the migrator (the owner of all Fortunex tables) before ``migrate`` on every deployment,
and again after it so that new tables are covered (default privileges handle tables created
later by the same owner).

``fx_app``:
* can log in, has no BYPASSRLS and owns nothing, so row-level security always applies to it;
* reads/writes business schemas; audit: SELECT and INSERT only;
* cannot create objects anywhere.

The password comes from the environment variable named by --password-env (Key Vault secret in
Azure). It is passed as a bind parameter, never interpolated into SQL text.
"""

from __future__ import annotations

import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

APP_ROLE = "fx_app"
BUSINESS_SCHEMAS = ["core", "adm", "pd", "mer", "src", "qa", "com", "fin", "hr", "rpt", "ai", "doc"]
APPEND_ONLY_SCHEMAS = ["audit"]


class Command(BaseCommand):
    help = "Create/refresh the fx_app database role and its grants."

    def add_arguments(self, parser):
        parser.add_argument("--password-env", default="DB_APP_PASSWORD")

    @transaction.atomic
    def handle(self, *args, password_env: str, **options):
        password = os.environ.get(password_env)
        if not password or len(password) < 24:
            raise CommandError(f"{password_env} must hold a password of at least 24 characters.")

        with connection.cursor() as c:
            c.execute("SELECT current_user, current_database()")
            owner, database = c.fetchone()
            c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [APP_ROLE])
            verb = "ALTER" if c.fetchone() else "CREATE"
            # Role options cannot be bound parameters; format the literal with PostgreSQL itself.
            c.execute(
                "SELECT format('%%s ROLE %%I LOGIN NOINHERIT NOCREATEDB NOCREATEROLE PASSWORD %%L',"
                " %s, %s, %s)",
                [verb, APP_ROLE, password],
            )
            c.execute(c.fetchone()[0])
            c.execute(f'GRANT CONNECT ON DATABASE "{database}" TO {APP_ROLE}')

            for schema in BUSINESS_SCHEMAS + APPEND_ONLY_SCHEMAS:
                c.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
                c.execute(f"REVOKE CREATE ON SCHEMA {schema} FROM PUBLIC")
                c.execute(f"GRANT USAGE ON SCHEMA {schema} TO {APP_ROLE}")
                c.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {APP_ROLE}")
                c.execute(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {schema} TO {APP_ROLE}")
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
                )
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT EXECUTE ON FUNCTIONS TO {APP_ROLE}"
                )

            for schema in BUSINESS_SCHEMAS:
                c.execute(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {APP_ROLE}"
                )
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
                )
            for schema in APPEND_ONLY_SCHEMAS:
                c.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA {schema} FROM {APP_ROLE}")
                c.execute(f"GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA {schema} TO {APP_ROLE}")
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT SELECT, INSERT ON TABLES TO {APP_ROLE}"
                )
            # Django bookkeeping tables live in public; the API only reads them.
            c.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
            c.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")

        action = "created" if verb == "CREATE" else "updated"
        self.stdout.write(f"{action} role {APP_ROLE}; grants refreshed (owner {owner})")
