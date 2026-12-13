import os

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from localdemo import guard


class LocalDemoConfig(AppConfig):
    name = "localdemo"
    verbose_name = "Local demo (development only)"

    def ready(self) -> None:
        found = guard.problems(debug=settings.DEBUG, allowed_hosts=settings.ALLOWED_HOSTS, environ=os.environ)
        if found:
            raise ImproperlyConfigured("The local demo must not run here. " + " ".join(found))
        from fortunex.shared_kernel.application.authorization import set_permission_checker
        from localdemo.access import DemoPermissionChecker

        set_permission_checker(DemoPermissionChecker())
