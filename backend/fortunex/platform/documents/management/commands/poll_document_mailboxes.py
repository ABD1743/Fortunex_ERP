"""Take in attachments of new e-mails in the intake mailboxes (``DOCUMENT_MAILBOXES``).

Scheduled every 5 minutes (Container Apps job, owner database role). Idempotent.
"""

from uuid import uuid4

from django.core.management.base import BaseCommand

from fortunex.platform.documents import mailbox
from fortunex.shared_kernel.application.context import RequestContext, use_context


class Command(BaseCommand):
    help = "Read new e-mails of the document intake mailboxes through Microsoft Graph."

    def handle(self, *args, **options):
        ctx = RequestContext(correlation_id=f"job-mailboxes-{uuid4().hex[:12]}", channel="job")
        with use_context(ctx):
            result = mailbox.poll_all()
        self.stdout.write(f"messages={result.messages} files={result.files} errors={len(result.errors)}")
        for error in result.errors:
            self.stderr.write(error)
        if result.errors:
            raise SystemExit(1)  # the job run shows as failed in Azure Monitor
