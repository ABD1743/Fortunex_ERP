"""The foreign keys behind ``customer_party_id`` of documents and AI drafts.

Both belong to the platform, which may not depend on a business module, so they store the party as
a plain id; the masters module, which owns parties, adds the constraints.
"""

from django.db import migrations

ADD = """
ALTER TABLE core.document ADD CONSTRAINT document_customer_party_fk
    FOREIGN KEY (customer_party_id) REFERENCES core.party (id) ON DELETE RESTRICT;
ALTER TABLE ai.draft ADD CONSTRAINT ai_draft_customer_party_fk
    FOREIGN KEY (customer_party_id) REFERENCES core.party (id) ON DELETE RESTRICT;
"""
DROP = """
ALTER TABLE ai.draft DROP CONSTRAINT IF EXISTS ai_draft_customer_party_fk;
ALTER TABLE core.document DROP CONSTRAINT IF EXISTS document_customer_party_fk;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("masters", "0006_company_bank_account_rls"),
        ("documents", "0003_document_team_and_customer"),
        ("ai", "0004_draft_team_and_customer"),
    ]
    operations = [migrations.RunSQL(ADD, reverse_sql=DROP)]
