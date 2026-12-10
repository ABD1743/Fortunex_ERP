"""Verify every audit hash chain. Exit code 1 if any chain is broken (for monitoring)."""

import sys

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Recompute all audit hash chains and report the first broken position per chain."

    def handle(self, *args, **options):
        broken = 0
        with connection.cursor() as cursor:
            cursor.execute("SELECT chain_key FROM audit.chain_head ORDER BY chain_key")
            keys = [row[0] for row in cursor.fetchall()]
            for key in keys:
                cursor.execute("SELECT audit.verify_chain(%s)", [key])
                position = cursor.fetchone()[0]
                if position is not None:
                    broken += 1
                    self.stderr.write(f"BROKEN chain={key} at chain_no={position}")
        self.stdout.write(f"chains={len(keys)} broken={broken}")
        if broken:
            sys.exit(1)
