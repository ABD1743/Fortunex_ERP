"""Seal new audit rows into their hash chains. Scheduled every minute (Container Apps job)."""

from django.core.management.base import BaseCommand
from django.db import connection, transaction


class Command(BaseCommand):
    help = "Compute hash-chain links for audit rows that are not sealed yet."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=5000)
        parser.add_argument("--max-batches", type=int, default=100)

    def handle(self, *args, batch: int, max_batches: int, **options):
        total = 0
        for _ in range(max_batches):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SELECT audit.seal(%s)", [batch])
                sealed = cursor.fetchone()[0]
            total += sealed
            if sealed < batch:
                break
        self.stdout.write(f"sealed={total}")
