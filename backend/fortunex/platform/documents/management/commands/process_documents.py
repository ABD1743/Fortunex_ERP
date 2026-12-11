"""Work the document processing queue: scan, unpack, read (with OCR) and classify.

Scheduled every minute (Container Apps job, owner database role). Each run keeps polling for up
to ``--duration`` seconds so new uploads are picked up within seconds; overlapping runs are safe
(SKIP LOCKED, leases). ``--duration 0`` processes what is due and stops (development, tests).
"""

from uuid import uuid4

from django.core.management.base import BaseCommand

from fortunex.platform.documents import pipeline
from fortunex.shared_kernel.application.context import RequestContext, use_context


class Command(BaseCommand):
    help = "Process queued documents (malware scan, unpack, read, OCR, classify)."

    def add_arguments(self, parser):
        parser.add_argument("--duration", type=float, default=55.0, help="Seconds to keep polling for work.")
        parser.add_argument("--max-jobs", type=int, default=500, help="Jobs handled in this run at most.")

    def handle(self, *args, duration: float, max_jobs: int, **options):
        ctx = RequestContext(correlation_id=f"job-documents-{uuid4().hex[:12]}", channel="job")
        with use_context(ctx):
            result = pipeline.work(duration=duration, max_jobs=max_jobs)
        self.stdout.write(f"done={result.done} retried={result.retried} failed={result.failed}")
        for error in result.errors:
            self.stderr.write(f"failed for good: {error}")
