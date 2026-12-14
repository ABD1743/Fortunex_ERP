"""Keep waiting approvals moving: who may decide them, reminders and escalations (SOP rule R41).

Roles, team memberships and stand-ins start and end by date, so each run first looks again at who
may decide every waiting step.

Scheduled every 15 minutes (Container Apps job, owner database role). Idempotent: a reminder or
escalation is sent at most once per step, and concurrent runs skip rows another run holds.
"""

from uuid import uuid4

from django.core.management.base import BaseCommand

from fortunex.platform.approvals import services
from fortunex.shared_kernel.application.context import RequestContext, use_context


class Command(BaseCommand):
    help = "Send due approval reminders and escalate approvals still pending after their deadline."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=None, help="Steps per kind handled in this run.")

    def handle(self, *args, batch: int | None, **options):
        ctx = RequestContext(correlation_id=f"job-approval-deadlines-{uuid4().hex[:12]}", channel="job")
        with use_context(ctx):
            result = services.process_deadlines(batch=batch)
        self.stdout.write(
            f"refreshed={result.refreshed} reminded={result.reminded} escalated={result.escalated} "
            f"escalation_failed={result.escalation_failed} errors={result.errors}"
        )
        if result.errors:
            raise SystemExit(1)  # the job run shows as failed in Azure Monitor
