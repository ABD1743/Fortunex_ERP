"""Create or refresh the local demo: database, API role, standard data, demo people and buyers.

Safe to repeat: what exists is kept. ``--reset`` deletes the demo database and its documents first,
for a clean demonstration. It only ever touches ``localdemo.config.DATABASE``, never the development
database. Run with ``--settings config.settings.localdemo`` (``scripts/local-demo.ps1`` does).
"""

from __future__ import annotations

import os
import secrets
import shutil
from pathlib import Path
from uuid import uuid4

import psycopg
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from psycopg import sql

from fortunex.modules.masters import services as masters
from fortunex.modules.masters.models import BusinessTeamCustomer, Currency, Party
from fortunex.platform.access.domain.rules import GrantStatus
from fortunex.platform.access.models import BusinessTeam, BusinessTeamMember, UserRole
from fortunex.platform.access.services import RoleGrant, grant_role
from fortunex.platform.approvals import services as approvals
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.identity.models import User
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import RequestContext, use_context
from localdemo import config
from localdemo.people import PEOPLE, Person

PASSWORD_ENV = "LOCAL_DEMO_API_PASSWORD"  # noqa: S105 (the variable's name)

#: Buyers of the ERP Agent's sample documents. Left out on purpose: the Colombian Falabella company,
#: so a demonstration can show an order waiting until its buyer is added and approved. The last
#: column is the teams that serve the buyer: with one team the ERP gives it the buyer's documents.
BUYERS = (
    ("FALCL", "Falabella Chile", "CL", ("RANI",)),
    ("FALRET", "FALABELLA RETAIL S.A.", "CL", ("RANI",)),
    ("WMT", "WAL-MART STORES, INC.", "US", ("AMIT", "RANI", "VANDANA")),
)


class Command(BaseCommand):
    help = "Create or refresh the local demo database, people and standard data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset", action="store_true", help="Delete the demo's data and documents first."
        )

    def handle(self, *args, reset: bool, **options):
        if connection.settings_dict["NAME"] != config.DATABASE:
            raise CommandError("Run this with --settings config.settings.localdemo.")
        if os.environ.get("LOCAL_DEMO_PROCESS") == "api":
            raise CommandError("The demo is prepared with the owner login, not with the API's.")
        self._database(reset)
        call_command("migrate", interactive=False, verbosity=0)
        self._api_role()
        if not config.FIELD_KEY_FILE.is_file():
            config.FIELD_KEY_FILE.write_text(Fernet.generate_key().decode(), encoding="utf-8")
        with transaction.atomic():
            call_command("bootstrap_group", verbosity=0, stdout=self._quiet())
            call_command("sync_permissions", stdout=self._quiet())
            call_command("seed_access", stdout=self._quiet())
            call_command("seed_approval_policies", stdout=self._quiet())
            call_command("seed_document_types", stdout=self._quiet())
            call_command("seed_ai_prompts", stdout=self._quiet())
        call_command("ensure_audit_partitions", stdout=self._quiet())
        for person in PEOPLE:
            call_command(
                "provision_user",
                email=person.email,
                name=person.name,
                companies=",".join(person.companies),
                default=person.companies[0],
                entra_oid=person.object_id,
                stdout=self._quiet(),
            )
        for person in PEOPLE:
            self._access(person)
        created = self._masters()
        self.stdout.write(
            f"Local demo ready: database {config.DATABASE}, {len(PEOPLE)} people, "
            f"{created} buyers added, {len(BUYERS) - created} kept."
        )

    @staticmethod
    def _quiet():
        return open(os.devnull, "w", encoding="utf-8")

    def _database(self, reset: bool) -> None:
        """CREATE DATABASE needs a connection to another database, outside a transaction."""
        params = connection.get_connection_params()
        login = {k: params[k] for k in ("user", "password", "host", "port", "sslmode") if params.get(k)}
        name = sql.Identifier(config.DATABASE)
        connection.close()
        try:
            with psycopg.connect(**login, dbname="postgres", autocommit=True) as server:
                if reset:
                    server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
                    documents = Path(settings.FORTUNEX["DOCUMENT_LOCAL_ROOT"])
                    if documents.is_dir():
                        shutil.rmtree(documents)
                    self.stdout.write("The demo's earlier data and documents are deleted.")
                exists = server.execute(
                    "SELECT 1 FROM pg_database WHERE datname = %s", [config.DATABASE]
                ).fetchone()
                if not exists:
                    server.execute(
                        sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(name)
                    )
        except psycopg.OperationalError as exc:
            raise CommandError(
                "PostgreSQL does not accept the login of backend/.env (DB_USER, DB_PASSWORD, DB_HOST, "
                "DB_PORT). Check that the PostgreSQL service runs."
            ) from exc
        except psycopg.errors.InsufficientPrivilege as exc:
            raise CommandError("The login of backend/.env may not create databases (CREATEDB).") from exc

    def _api_role(self) -> None:
        path = config.API_PASSWORD_FILE
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        os.environ[PASSWORD_ENV] = path.read_text(encoding="utf-8").strip()
        try:
            call_command(
                "bootstrap_db_roles",
                role=config.API_ROLE,
                password_env=PASSWORD_ENV,
                stdout=self._quiet(),
            )
        finally:
            del os.environ[PASSWORD_ENV]

    @staticmethod
    def _access(person: Person) -> None:
        """The person's real role and team, through the same rules as in production."""
        user = User.objects.get(email=person.email)
        with transaction.atomic():
            if not UserRole.objects.filter(
                user=user, role__code=person.role, status=GrantStatus.ACTIVE
            ).exists():
                grant_role(user.group_id, RoleGrant(user.pk, person.role, "Local demo"))
            if person.team is None:
                return
            team = BusinessTeam.objects.get(group_id=user.group_id, code=person.team)
            if not BusinessTeamMember.objects.filter(business_team=team, user=user).exists():
                BusinessTeamMember.objects.create(
                    group_id=user.group_id, business_team=team, user=user, team_role=person.team_role
                )

    def _masters(self) -> int:
        """USD and the sample buyers, through the same services and approval as the screens use."""
        Currency.objects.filter(code="USD", is_active=False).update(is_active=True)
        people = {p.key: p for p in PEOPLE}
        created = 0
        for code, name, country, _ in BUYERS:
            if Party.objects.filter(code=code).exists():
                continue
            with transaction.atomic():
                with use_context(_context(people["merchandiser"])):
                    party = masters.create_party(
                        masters.PartyInput(code=code, name=name, roles=["CUSTOMER"], country_code=country),
                        confirm_not_duplicate=True,
                    )
                    party = masters.submit_party(party.pk, party.row_version)
                request = ApprovalRequest.objects.get(subject_id=party.pk)
                with use_context(_context(people["commercial.head"])):
                    approvals.decide(
                        request.pk,
                        Decision.APPROVE,
                        expected_version=request.row_version,
                        comment="Demo",
                    )
            created += 1
        for code, _, _, teams in BUYERS:
            party = Party.objects.get(code=code)
            for team in BusinessTeam.objects.filter(group_id=party.group_id, code__in=teams):
                BusinessTeamCustomer.objects.get_or_create(
                    group_id=party.group_id, business_team=team, party=party, company=None
                )
        return created


def _context(person: Person) -> RequestContext:
    user = User.objects.get(email=person.email)
    companies = tuple(Company.objects.filter(code__in=person.companies).values_list("pk", flat=True))
    return RequestContext(
        correlation_id=f"local-demo-{uuid4().hex[:12]}",
        user_id=user.pk,
        group_id=user.group_id,
        company_ids=companies,
        active_company_id=companies[0],
        channel="job",
    )
