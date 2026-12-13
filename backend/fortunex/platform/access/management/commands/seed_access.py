"""Create the standard roles, separation-of-duties rules and business teams of a tenant group."""

from django.core.management.base import BaseCommand
from django.db import transaction

from fortunex.platform.access.operator import find_group
from fortunex.platform.access.seed import seed_standard_access


class Command(BaseCommand):
    help = "Create missing standard roles, role conflicts and business teams (every deployment)."

    def add_arguments(self, parser):
        parser.add_argument("--group", default="FORTUNEX", help="Tenant group code.")

    @transaction.atomic
    def handle(self, *args, group: str, **options):
        r = seed_standard_access(find_group(group).pk)
        self.stdout.write(
            f"roles created={len(r.roles)} conflicts={r.conflicts} teams={len(r.teams)} "
            f"permissions given={r.granted}"
        )
