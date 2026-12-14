"""Write first passwords for people who have a login but no password yet, or a new one for some.

The passwords exist in the file only. Hand each person theirs, then delete the file. They only serve
to choose a password of one's own and run out after ``FIRST_PASSWORD_DAYS``.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.access.operator import explain, find_group, operator_context
from fortunex.platform.identity import password_sign_in
from fortunex.platform.identity.models import User
from fortunex.platform.tenancy.models import TenantGroup
from fortunex.shared_kernel.application.context import use_context
from fortunex.shared_kernel.domain.errors import DomainError


class Command(BaseCommand):
    help = "Issue first passwords into a new CSV file."

    def add_arguments(self, parser):
        parser.add_argument("--file", type=Path, required=True, help="New file for the passwords (.csv)")
        parser.add_argument(
            "--login", action="append", default=[], help="Only this employee ID or e-mail (may be repeated)"
        )
        parser.add_argument("--group", default="FORTUNEX")

    def handle(self, *args, file: Path, login: list[str], group: str, **options):
        if not settings.FORTUNEX["PASSWORD_SIGN_IN"]:
            raise CommandError("PASSWORD_SIGN_IN is off here: nobody could sign in with a password.")
        tenant = find_group(group)
        users = _chosen(tenant, login) if login else _without_password(tenant)
        if not users:
            self.stdout.write("Everybody already has a password.")
            return
        # Created for this user only, and never over an existing file.
        try:
            handle = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as exc:
            raise CommandError(f"Cannot create {file}: {exc.strerror}") from exc
        written = False
        try:
            # The file is complete before the passwords are saved: none can exist that nobody knows.
            with (
                transaction.atomic(),
                use_context(operator_context(tenant)),
                os.fdopen(handle, "w", encoding="utf-8-sig", newline="") as out,
            ):
                sheet = csv.writer(out)
                sheet.writerow(["Sign in with", "Name", "First password", "Valid until"])
                for user in users:
                    password, until = password_sign_in.issue_first_password(user)
                    name = user.display_name.lstrip("=+-@")  # a spreadsheet would read a formula
                    login_text = user.sign_in_name or user.email
                    sheet.writerow([login_text, name, password, f"{until:%d %b %Y}"])
            written = True
        except DomainError as exc:
            raise CommandError(explain(exc)) from exc
        finally:
            if not written:
                file.unlink(missing_ok=True)
        self.stdout.write(
            f"{len(users)} first passwords are in {file}. Hand them out one by one, then delete the file."
        )


def _chosen(tenant: TenantGroup, logins: list[str]) -> list[User]:
    users = []
    for text in logins:
        user = password_sign_in.find_by_login(text)
        if user is None or user.group_id != tenant.pk:
            raise CommandError(f"There is no login {text}.")
        users.append(user)
    return users


def _without_password(tenant: TenantGroup) -> list[User]:
    rows = User.objects.filter(
        group=tenant, is_active=True, is_service_account=False, credential__isnull=True
    )
    return list(rows.order_by("display_name"))
