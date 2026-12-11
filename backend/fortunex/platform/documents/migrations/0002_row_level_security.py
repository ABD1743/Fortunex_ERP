"""Row-level security for documents and intake.

* Company-scoped (a user sees and writes only rows of companies they may access): documents,
  versions, intake batches and items, processing jobs.
* Group-scoped: document types, and stored files. A stored file is content shared by hash; any
  company of the group that receives the same bytes points at the same row (no second upload,
  no second scan). Its name and owner company live on the company-scoped version, not here.
* ``core.document_mailbox`` has RLS enabled and **no policy**: only the owner role (the mailbox
  job) reads it; the API role sees nothing.

The worker runs as the owner role (exempt), because processing is cross-company.
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import company_rls, drop_rls, group_rls

COMPANY_TABLES = ("document", "document_version", "intake_batch", "intake_item", "document_job")
GROUP_TABLES = ("document_type", "stored_file")

MAILBOX = "ALTER TABLE core.document_mailbox ENABLE ROW LEVEL SECURITY;"
DROP_MAILBOX = "ALTER TABLE core.document_mailbox DISABLE ROW LEVEL SECURITY;"


class Migration(migrations.Migration):
    dependencies = [("documents", "0001_initial")]
    operations = [
        *(migrations.RunSQL(company_rls("core", t), reverse_sql=drop_rls("core", t)) for t in COMPANY_TABLES),
        *(migrations.RunSQL(group_rls("core", t), reverse_sql=drop_rls("core", t)) for t in GROUP_TABLES),
        migrations.RunSQL(MAILBOX, reverse_sql=DROP_MAILBOX),
    ]
