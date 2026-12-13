"""Copy the permissions declared in code to adm.permission (every deployment, after migrate)."""

from django.core.management.base import BaseCommand
from django.db import transaction

from fortunex.platform.access.seed import sync_permissions


class Command(BaseCommand):
    help = "Update the permission catalogue from the code."

    @transaction.atomic
    def handle(self, *args, **options):
        r = sync_permissions()
        self.stdout.write(
            f"permissions added={len(r.added)} changed={len(r.changed)} retired={len(r.retired)} "
            f"given to roles={r.granted}"
        )
        for code in r.retired:
            self.stdout.write(f"retired {code}: no longer used by the code")
