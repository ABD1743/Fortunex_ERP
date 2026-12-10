"""Create upcoming monthly partitions of audit.audit_log. Run daily and on every deployment."""

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Ensure monthly audit-log partitions exist ahead of time."

    def add_arguments(self, parser):
        parser.add_argument("--months-ahead", type=int, default=settings.FORTUNEX["AUDIT_PARTITIONS_AHEAD"])

    def handle(self, *args, months_ahead: int, **options):
        with connection.cursor() as cursor:
            cursor.execute("SELECT audit.ensure_partitions(%s)", [months_ahead])
            created = cursor.fetchone()[0]
        self.stdout.write(f"created={created}")
