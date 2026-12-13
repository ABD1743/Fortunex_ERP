"""SQL helpers for PostgreSQL row-level security, used inside module migrations.

The API connects as ``fx_app`` (NOBYPASSRLS). For every request the platform sets, inside the
request transaction:

    app.group_id    = '<uuid>'
    app.company_ids = '{<uuid>,<uuid>}'
    app.user_id     = '<uuid>'

Policies read them through ``core.fx_group_id()`` and ``core.fx_company_ids()`` (created by
the first tenancy migration). RLS is enabled but not forced: the table owner ``fx_migrator``
(migrations, bootstrap and maintenance jobs) is exempt, which is the only way this works on
Azure Database for PostgreSQL, where BYPASSRLS cannot be granted. The API never connects as
the owner. With no context set, every policy evaluates to false: a bug that
forgets the context returns nothing instead of leaking another company's data.

Usage in a migration::

    migrations.RunSQL(company_rls("core", "location"), reverse_sql=drop_rls("core", "location"))
"""

from __future__ import annotations

import re

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _q(schema: str, table: str) -> str:
    for part in (schema, table):
        if not _IDENT.match(part):
            raise ValueError(f"Unsafe SQL identifier: {part!r}")
    return f'"{schema}"."{table}"'


def company_rls(schema: str, table: str, column: str = "company_id") -> str:
    """Rows visible and writable only for companies in app.company_ids."""
    t = _q(schema, table)
    if not _IDENT.match(column):
        raise ValueError(f"Unsafe SQL identifier: {column!r}")
    return f"""
        ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY company_isolation ON {t}
            USING ({column} = ANY (core.fx_company_ids()))
            WITH CHECK ({column} = ANY (core.fx_company_ids()));
    """


def group_rls(schema: str, table: str, column: str = "group_id") -> str:
    """Rows visible and writable only inside the current tenant group."""
    t = _q(schema, table)
    if not _IDENT.match(column):
        raise ValueError(f"Unsafe SQL identifier: {column!r}")
    return f"""
        ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY group_isolation ON {t}
            USING ({column} = core.fx_group_id())
            WITH CHECK ({column} = core.fx_group_id());
    """


def group_rls_no_delete(schema: str, table: str, column: str = "group_id") -> str:
    """Like :func:`group_rls`, but rows can never be deleted: RLS has no DELETE policy, so a DELETE
    by the API role finds no rows. For history that is ended, not removed (roles, scopes …)."""
    t = _q(schema, table)
    if not _IDENT.match(column):
        raise ValueError(f"Unsafe SQL identifier: {column!r}")
    mine = f"{column} = core.fx_group_id()"
    return f"""
        ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY group_read ON {t} FOR SELECT USING ({mine});
        CREATE POLICY group_insert ON {t} FOR INSERT WITH CHECK ({mine});
        CREATE POLICY group_update ON {t} FOR UPDATE USING ({mine}) WITH CHECK ({mine});
    """


def drop_rls(schema: str, table: str) -> str:
    t = _q(schema, table)
    return f"""
        DROP POLICY IF EXISTS company_isolation ON {t};
        DROP POLICY IF EXISTS group_isolation ON {t};
        DROP POLICY IF EXISTS group_read ON {t};
        DROP POLICY IF EXISTS group_insert ON {t};
        DROP POLICY IF EXISTS group_update ON {t};
        ALTER TABLE {t} DISABLE ROW LEVEL SECURITY;
    """
