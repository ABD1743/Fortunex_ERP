"""Delete old notifications and e-mail deliveries (retention in notifications.domain.rules). Daily."""

from uuid import uuid4

from django.core.management.base import BaseCommand

from fortunex.platform.notifications import services
from fortunex.shared_kernel.application.context import RequestContext, use_context


class Command(BaseCommand):
    help = "Delete read notifications after 180 days, unread after 365, and deliveries after 90."

    def handle(self, *args, **options):
        ctx = RequestContext(correlation_id=f"job-notify-purge-{uuid4().hex[:12]}", channel="job")
        with use_context(ctx):
            result = services.purge()
        self.stdout.write(f"notifications={result.notifications} deliveries={result.deliveries}")
