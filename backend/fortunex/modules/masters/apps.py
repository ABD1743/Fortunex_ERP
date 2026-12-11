from django.apps import AppConfig


class MastersConfig(AppConfig):
    name = "fortunex.modules.masters"
    label = "masters"
    verbose_name = "Master data"

    def ready(self) -> None:
        from fortunex.modules.masters import approval

        approval.install()
