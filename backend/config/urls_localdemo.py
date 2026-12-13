"""The API plus the local demo's sign-in (``config.settings.localdemo`` only)."""

from django.urls import include, path

from config.urls import urlpatterns as api

urlpatterns = [*api, path("localdemo/", include("localdemo.urls"))]
