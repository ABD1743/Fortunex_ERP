"""Work the AI queue: classify, extract, validate, check rules and generate drafts.

Scheduled every minute (Container Apps job, owner database role). Each run keeps polling for up to
``--duration`` seconds; overlapping runs are safe (SKIP LOCKED, leases). ``--duration 0``
processes what is due and stops (development, tests).
"""

from uuid import uuid4

from django.core.management.base import BaseCommand

from fortunex.platform.ai import worker
from fortunex.shared_kernel.application.context import RequestContext, use_context


class Command(BaseCommand):
    help = "Process queued AI extraction runs (classify, extract, validate, rules, drafts)."

    def add_arguments(self, parser):
        parser.add_argument("--duration", type=float, default=55.0, help="Seconds to keep polling for work.")
        parser.add_argument("--max-runs", type=int, default=200, help="Runs handled in this run at most.")

    def handle(self, *args, duration: float, max_runs: int, **options):
        ctx = RequestContext(correlation_id=f"job-ai-{uuid4().hex[:12]}", channel="job")
        with use_context(ctx):
            result = worker.work(duration=duration, max_runs=max_runs)
        self.stdout.write(f"done={result.done} retried={result.retried} failed={result.failed}")
        for error in result.errors:
            self.stderr.write(f"failed for good: run {error}")
