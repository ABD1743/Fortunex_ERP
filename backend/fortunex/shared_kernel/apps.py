from django.apps import AppConfig


class SharedKernelConfig(AppConfig):
    name = "fortunex.shared_kernel"
    label = "shared_kernel"
    verbose_name = "Shared kernel"
    default_auto_field = "django.db.models.BigAutoField"
