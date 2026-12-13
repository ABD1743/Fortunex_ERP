from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class AccessConfig(AppConfig):
    name = "fortunex.platform.access"
    label = "access"
    verbose_name = "Roles and data scope"

    def ready(self) -> None:
        from fortunex.platform.access import notifications

        autodiscover_modules("permissions")  # every app's permission catalogue
        notifications.install()
