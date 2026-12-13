"""One business order, one ERP record: ``ai.draft.dedupe_key`` and its unique constraint.

Existing drafts get their key from the payload and matches they already hold. If an order was already
sent or saved twice, the first draft keeps the key and the others stay without one: history is not
changed, and the constraint holds from here on.
"""

from django.conf import settings
from django.db import migrations, models

from fortunex.platform.ai.domain.dedupe import order_key

COMMITTED = ("PENDING_APPROVAL", "SAVED")


def fill_keys(apps, schema_editor):
    Draft = apps.get_model("ai", "Draft")
    taken = set()
    for draft in Draft.objects.using(schema_editor.connection.alias).order_by("created_at").iterator():
        key = order_key(draft.schema_name, draft.payload or {}, draft.matches or {})
        if not key:
            continue
        if draft.status in COMMITTED:
            if (draft.company_id, key) in taken:
                continue
            taken.add((draft.company_id, key))
        Draft.objects.using(schema_editor.connection.alias).filter(pk=draft.pk).update(dedupe_key=key)


class Migration(migrations.Migration):
    dependencies = [
        ("ai", "0002_row_level_security"),
        ("documents", "0002_row_level_security"),
        ("tenancy", "0005_business_holiday_rls"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="draft",
            name="dedupe_key",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Buyer and PO number, normalised: one order, one key",
                max_length=200,
            ),
        ),
        migrations.RunPython(fill_keys, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name="draft",
            index=models.Index(fields=["company", "dedupe_key"], name="ai_draft_dedupe_ix"),
        ),
        migrations.AddConstraint(
            model_name="draft",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("status__in", ["PENDING_APPROVAL", "SAVED"]),
                    models.Q(("dedupe_key", ""), _negated=True),
                ),
                fields=("company", "dedupe_key"),
                name="ai_draft_order_uq",
            ),
        ),
    ]
