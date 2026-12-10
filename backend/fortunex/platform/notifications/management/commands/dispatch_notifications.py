"""Send due notification e-mails through the configured sender (Microsoft Graph in Azure).

Scheduled every minute (Container Apps job, owner database role). One transaction per delivery,
SKIP LOCKED, so parallel or overlapping runs never send the same delivery at the same time.
"""

from uuid import uuid4

from django.core.management.base import BaseCommand

from fortunex.platform.notifications import services
from fortunex.shared_kernel.application.context import RequestContext, use_context


class Command(BaseCommand):
    help = "Send due notification e-mails, retrying temporary failures with back-off."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=None, help="Deliveries handled in this run.")

    def handle(self, *args, batch: int | None, **options):
        ctx = RequestContext(correlation_id=f"job-notify-{uuid4().hex[:12]}", channel="job")
        with use_context(ctx):
            result = services.dispatch_due(batch=batch)
        self.stdout.write(
            f"sent={result.sent} retried={result.retried} failed={result.failed} "
            f"skipped={result.skipped} errors={len(result.errors)}"
        )
        for error in result.errors:
            self.stderr.write(error)
        if result.errors:
            raise SystemExit(1)  # the job run shows as failed in Azure Monitor
