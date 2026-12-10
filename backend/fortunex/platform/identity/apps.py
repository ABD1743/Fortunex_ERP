from django.apps import AppConfig


class IdentityConfig(AppConfig):
    name = "fortunex.platform.identity"
    label = "identity"
    verbose_name = "Identity & access"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fortunex.platform.identity.api import schema  # noqa: F401  (registers OpenAPI extension)
