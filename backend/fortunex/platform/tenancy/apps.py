from django.apps import AppConfig


class TenancyConfig(AppConfig):
    name = "fortunex.platform.tenancy"
    label = "tenancy"
    verbose_name = "Tenancy (groups, companies, locations)"
    default_auto_field = "django.db.models.BigAutoField"
