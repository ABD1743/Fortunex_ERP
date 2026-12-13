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
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

APP_ROLE = "fx_app"
ROLE_NAME = re.compile(r"fx_[a-z0-9_]{1,40}")
BUSINESS_SCHEMAS = ["core", "adm", "pd", "mer", "src", "qa", "com", "fin", "hr", "rpt", "ai", "doc"]
APPEND_ONLY_SCHEMAS = ["audit"]


class Command(BaseCommand):
    help = "Create/refresh the fx_app database role and its grants."

    def add_arguments(self, parser):
        parser.add_argument("--password-env", default="DB_APP_PASSWORD")
        parser.add_argument(
            "--role",
            default=APP_ROLE,
            help="Name of the login role (another one for a second database)",
        )

    @transaction.atomic
    def handle(self, *args, password_env: str, role: str = APP_ROLE, **options):
        if not ROLE_NAME.fullmatch(role):  # it becomes part of the SQL text below
            raise CommandError("--role must look like fx_app: lower-case letters, digits and underscores.")
        password = os.environ.get(password_env)
        if not password or len(password) < 24:
            raise CommandError(f"{password_env} must hold a password of at least 24 characters.")

        with connection.cursor() as c:
            c.execute("SELECT current_user, current_database()")
            owner, database = c.fetchone()
            c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
            verb = "ALTER" if c.fetchone() else "CREATE"
            # Role options cannot be bound parameters; format the literal with PostgreSQL itself.
            c.execute(
                "SELECT format('%%s ROLE %%I LOGIN NOINHERIT NOCREATEDB NOCREATEROLE PASSWORD %%L',"
                " %s, %s, %s)",
                [verb, role, password],
            )
            c.execute(c.fetchone()[0])
            c.execute(f'GRANT CONNECT ON DATABASE "{database}" TO {role}')

            for schema in BUSINESS_SCHEMAS + APPEND_ONLY_SCHEMAS:
                c.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
                c.execute(f"REVOKE CREATE ON SCHEMA {schema} FROM PUBLIC")
                c.execute(f"GRANT USAGE ON SCHEMA {schema} TO {role}")
                c.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {role}")
                c.execute(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {schema} TO {role}")
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT USAGE, SELECT ON SEQUENCES TO {role}"
                )
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT EXECUTE ON FUNCTIONS TO {role}"
                )

            for schema in BUSINESS_SCHEMAS:
                c.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role}")
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
                )
            for schema in APPEND_ONLY_SCHEMAS:
                c.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA {schema} FROM {role}")
                c.execute(f"GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA {schema} TO {role}")
                c.execute(
                    f'ALTER DEFAULT PRIVILEGES FOR ROLE "{owner}" IN SCHEMA {schema} '
                    f"GRANT SELECT, INSERT ON TABLES TO {role}"
                )
            # Django bookkeeping tables live in public; the API only reads them.
            c.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
            c.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}")

        action = "created" if verb == "CREATE" else "updated"
        self.stdout.write(f"{action} role {role}; grants refreshed (owner {owner})")
