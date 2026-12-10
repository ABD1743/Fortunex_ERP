"""Row-level security for notifications.

* ``core.notification``: anyone in the group may create one (the producer acts for the
  recipient). Only the recipient may update it (mark it read), and only while they can still
  access its company. It is readable by the recipient and by the user who created it: the
  producer must see the rows it just inserted to attach their e-mail deliveries, and it already
  knows their content. The API lists only the caller's own notifications. Nobody but the owner
  role (purge job) may delete.
* ``core.notification_preference``: readable in the group, because a producer must know whether a
  recipient wants e-mail; created and changed only by the user it belongs to.
* ``core.notification_delivery``: group-scoped; read through the permission-checked delivery log
  and processed by the dispatch job (owner role).

Policies are split by command because INSERT must allow a row the inserting user cannot see.
"""

from django.db import migrations

from fortunex.shared_kernel.infrastructure.rls import drop_rls, group_rls

_COMPANY_VISIBLE = "(company_id IS NULL OR company_id = ANY (core.fx_company_ids()))"

NOTIFICATION = f"""
ALTER TABLE core.notification ENABLE ROW LEVEL SECURITY;
CREATE POLICY notification_insert ON core.notification FOR INSERT
    WITH CHECK (group_id = core.fx_group_id() AND {_COMPANY_VISIBLE});
CREATE POLICY notification_recipient_select ON core.notification FOR SELECT
    USING (
        group_id = core.fx_group_id()
        AND (recipient_id = core.fx_user_id() OR created_by = core.fx_user_id())
        AND {_COMPANY_VISIBLE}
    );
CREATE POLICY notification_recipient_update ON core.notification FOR UPDATE
    USING (group_id = core.fx_group_id() AND recipient_id = core.fx_user_id() AND {_COMPANY_VISIBLE})
    WITH CHECK (group_id = core.fx_group_id() AND recipient_id = core.fx_user_id());
"""
DROP_NOTIFICATION = """
DROP POLICY IF EXISTS notification_insert ON core.notification;
DROP POLICY IF EXISTS notification_recipient_select ON core.notification;
DROP POLICY IF EXISTS notification_recipient_update ON core.notification;
ALTER TABLE core.notification DISABLE ROW LEVEL SECURITY;
"""

PREFERENCE = """
ALTER TABLE core.notification_preference ENABLE ROW LEVEL SECURITY;
CREATE POLICY notification_preference_select ON core.notification_preference FOR SELECT
    USING (group_id = core.fx_group_id());
CREATE POLICY notification_preference_insert ON core.notification_preference FOR INSERT
    WITH CHECK (group_id = core.fx_group_id() AND user_id = core.fx_user_id());
CREATE POLICY notification_preference_update ON core.notification_preference FOR UPDATE
    USING (group_id = core.fx_group_id() AND user_id = core.fx_user_id())
    WITH CHECK (group_id = core.fx_group_id() AND user_id = core.fx_user_id());
"""
DROP_PREFERENCE = """
DROP POLICY IF EXISTS notification_preference_select ON core.notification_preference;
DROP POLICY IF EXISTS notification_preference_insert ON core.notification_preference;
DROP POLICY IF EXISTS notification_preference_update ON core.notification_preference;
ALTER TABLE core.notification_preference DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("notifications", "0001_initial")]
    operations = [
        migrations.RunSQL(NOTIFICATION, reverse_sql=DROP_NOTIFICATION),
        migrations.RunSQL(PREFERENCE, reverse_sql=DROP_PREFERENCE),
        migrations.RunSQL(
            group_rls("core", "notification_delivery"), reverse_sql=drop_rls("core", "notification_delivery")
        ),
    ]
