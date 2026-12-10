"""Provision a user and grant access to selling entities.

Example::

    python manage.py provision_user --email it.admin@fortunex.example
        --name "IT Admin" --companies FX,HL --default FX

The Entra object id is bound automatically at first sign-in (matched by e-mail), or can be given.
"""

from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.models import Company, TenantGroup


class Command(BaseCommand):
    help = "Create or update a user and their company access."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--group", default="FORTUNEX")
        parser.add_argument("--companies", required=True, help="Comma-separated company codes")
        parser.add_argument("--default", help="Default company code")
        parser.add_argument("--entra-oid", type=UUID)

    @transaction.atomic
    def handle(self, *args, email, name, group, companies, default, entra_oid, **options):
        try:
            tenant = TenantGroup.objects.get(code=group)
        except TenantGroup.DoesNotExist as exc:
            raise CommandError(f"Tenant group {group} not found; run bootstrap_group first.") from exc
        codes = [c.strip().upper() for c in companies.split(",") if c.strip()]
        found = {c.code: c for c in Company.objects.filter(group=tenant, code__in=codes)}
        missing = sorted(set(codes) - set(found))
        if missing:
            raise CommandError(f"Unknown company codes: {', '.join(missing)}")
        default_code = (default or codes[0]).upper()
        if default_code not in found:
            raise CommandError("--default must be one of --companies")

        email = email.strip().lower()
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(
                email=email, display_name=name, group=tenant, entra_object_id=entra_oid
            )
            self.stdout.write(f"created user {email}")
        else:
            user.display_name = name
            if entra_oid:
                user.entra_object_id = entra_oid
            user.save()
            self.stdout.write(f"updated user {email}")

        UserCompanyAccess.objects.filter(user=user, is_default=True).exclude(
            company=found[default_code]
        ).update(is_default=False)
        for code, company in found.items():
            UserCompanyAccess.objects.update_or_create(
                user=user, company=company, defaults={"is_default": code == default_code}
            )
        self.stdout.write(f"access: {', '.join(sorted(found))} (default {default_code})")
