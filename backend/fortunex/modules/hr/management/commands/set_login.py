"""Switch a login off, for who leaves the company, or on again. Roles and history stay."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.access.operator import find_group, operator_context
from fortunex.platform.identity import password_sign_in
from fortunex.shared_kernel.application.context import use_context


class Command(BaseCommand):
    help = "Disable or enable a person's login. Works at once, for Microsoft sign-in too."

    def add_arguments(self, parser):
        parser.add_argument("login", help="Employee ID or e-mail")
        which = parser.add_mutually_exclusive_group(required=True)
        which.add_argument("--disable", action="store_false", dest="active")
        which.add_argument("--enable", action="store_true", dest="active")
        parser.add_argument("--group", default="FORTUNEX")

    @transaction.atomic
    def handle(self, *args, login: str, active: bool, group: str, **options):
        tenant = find_group(group)
        user = password_sign_in.find_by_login(login)
        if user is None or user.group_id != tenant.pk:
            raise CommandError(f"There is no login {login}.")
        with use_context(operator_context(tenant)):
            if user.is_active != active:
                user.is_active = active
                user.save(update_fields=["is_active"])
            if not active:
                password_sign_in.end_sessions(user)
        self.stdout.write(f"The login of {user.display_name} is {'on' if active else 'off'}.")
