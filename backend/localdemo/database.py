"""Databases on this PC's PostgreSQL, for the demo and for the local ERP."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import TextIO

import psycopg
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from psycopg import sql

PASSWORD_ENV = "LOCAL_API_PASSWORD"  # noqa: S105 (the variable's name)


def create_database(database: str, *, drop_first: bool = False) -> None:
    """CREATE DATABASE needs a connection to another database, outside a transaction."""
    params = connection.get_connection_params()
    login = {k: params[k] for k in ("user", "password", "host", "port", "sslmode") if params.get(k)}
    name = sql.Identifier(database)
    connection.close()
    try:
        with psycopg.connect(**login, dbname="postgres", autocommit=True) as server:
            if drop_first:
                server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
            found = server.execute("SELECT 1 FROM pg_database WHERE datname = %s", [database]).fetchone()
            if not found:
                server.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(name))
    except psycopg.OperationalError as exc:
        raise CommandError(
            "PostgreSQL does not accept the login of backend/.env (DB_USER, DB_PASSWORD, DB_HOST, "
            "DB_PORT). Check that the PostgreSQL service runs."
        ) from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise CommandError("The login of backend/.env may not create databases (CREATEDB).") from exc


def refresh_api_role(role: str, password_file: Path, out: TextIO) -> None:
    """The API's own login, with a password made on this PC. It cannot bypass row-level security."""
    if not password_file.is_file():
        password_file.parent.mkdir(parents=True, exist_ok=True)
        password_file.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    os.environ[PASSWORD_ENV] = password_file.read_text(encoding="utf-8").strip()
    try:
        call_command("bootstrap_db_roles", role=role, password_env=PASSWORD_ENV, stdout=out)
    finally:
        del os.environ[PASSWORD_ENV]
