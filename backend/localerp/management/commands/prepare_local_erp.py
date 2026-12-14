"""Create or bring up to date the database of the real ERP on this PC. Deletes nothing.

People come in afterwards with ``import_people``. Run with ``--settings config.settings.localerp``
(``scripts/local-erp.ps1`` does).
"""

from __future__ import annotations

import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from localdemo import config as demo
from localdemo.database import create_database, refresh_api_role
from localerp import config


class Command(BaseCommand):
    help = "Create or update the database, database login and standard data of the ERP on this PC."

    def handle(self, *args, **options):
        database = connection.settings_dict["NAME"]
        if "localerp" not in settings.INSTALLED_APPS or os.environ.get("LOCAL_ERP_PROCESS") == "api":
            raise CommandError("Run this with --settings config.settings.localerp and the owner login.")
        if database == demo.DATABASE:
            raise CommandError("DB_NAME in backend/.env is the demo's database. Choose another one.")
        create_database(database)
        call_command("migrate", interactive=False, verbosity=0)
        with open(os.devnull, "w", encoding="utf-8") as quiet:
            refresh_api_role(config.API_ROLE, config.API_PASSWORD_FILE, quiet)
            with transaction.atomic():
                for command in (
                    "bootstrap_group",
                    "sync_permissions",
                    "seed_access",
                    "seed_approval_policies",
                    "seed_document_types",
                    "seed_ai_prompts",
                ):
                    call_command(command, stdout=quiet)
            call_command("ensure_audit_partitions", stdout=quiet)
        self.stdout.write(f"Fortunex ERP is ready: database {database}.")
        if not settings.FORTUNEX["FIELD_ENCRYPTION_KEYS"]:
            self.stdout.write("Bank account numbers stay off until FIELD_ENCRYPTION_KEYS is in backend/.env.")
