import os

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from localdemo import guard


class LocalErpConfig(AppConfig):
    name = "localerp"
    verbose_name = "Fortunex ERP on one PC"

    def ready(self) -> None:
        found = guard.reachable_from_outside(allowed_hosts=settings.ALLOWED_HOSTS, environ=os.environ)
        if settings.DEBUG:
            found.append("DEBUG must be off: this database holds real people.")
        if found:
            raise ImproperlyConfigured("The local ERP must not run here. " + " ".join(found))
