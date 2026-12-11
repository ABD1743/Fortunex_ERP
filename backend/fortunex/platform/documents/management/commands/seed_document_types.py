"""Create the standard document types for a tenant group (every deployment; idempotent)."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.documents.seed import seed_document_types
from fortunex.platform.tenancy.models import TenantGroup


class Command(BaseCommand):
    help = "Create missing standard document types (Buyer PO, Cost sheet, Tech pack …)."

    def add_arguments(self, parser):
        parser.add_argument("--group", default="FORTUNEX", help="Tenant group code.")
        parser.add_argument("--reset", action="store_true", help="Restore standard names and settings.")

    @transaction.atomic
    def handle(self, *args, group: str, reset: bool, **options):
        tenant = TenantGroup.objects.filter(code=group).first()
        if tenant is None:
            raise CommandError(f"Tenant group {group} does not exist. Run bootstrap_group first.")
        created = seed_document_types(tenant.pk, reset=reset)
        self.stdout.write(f"document types created={created}")
