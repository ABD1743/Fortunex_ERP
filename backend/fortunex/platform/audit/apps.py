from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "fortunex.platform.audit"
    label = "audit"
    verbose_name = "Audit trail"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fortunex.platform.audit import signals  # noqa: F401  (connects model audit receivers)
