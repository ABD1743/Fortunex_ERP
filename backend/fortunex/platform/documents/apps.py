from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    name = "fortunex.platform.documents"
    label = "documents"
    verbose_name = "Documents and intake"

    def ready(self) -> None:
        from fortunex.platform.documents import notifications

        notifications.install()
