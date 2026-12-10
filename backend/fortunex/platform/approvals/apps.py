from django.apps import AppConfig


class ApprovalsConfig(AppConfig):
    name = "fortunex.platform.approvals"
    label = "approvals"
    verbose_name = "SOP approval engine"

    def ready(self) -> None:
        from fortunex.platform.approvals import notifications

        notifications.install()
