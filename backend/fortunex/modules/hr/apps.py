from django.apps import AppConfig


class HrConfig(AppConfig):
    name = "fortunex.modules.hr"
    label = "hr"
    verbose_name = "HR"

    def ready(self) -> None:
        from fortunex.modules.hr import notifications

        notifications.install()
