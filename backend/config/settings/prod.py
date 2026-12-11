"""Production and staging on Azure Container Apps (TLS terminated at Azure Front Door)."""

from .base import *

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 63072000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_REDIRECT_EXEMPT = [r"^health/"]  # container probes call plain HTTP inside the environment

# Notification e-mails carry absolute links: refuse to start with a sender but no https web address.
if FORTUNEX["EMAIL_SENDER"] and not FORTUNEX["WEB_BASE_URL"].startswith("https://"):
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("With EMAIL_SENDER set, WEB_BASE_URL must be the https web app address")

# Documents: never accept files without a malware scanner, and keep them in Azure Blob storage.
if FORTUNEX["DOCUMENT_SCANNER"] == "none":
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("DOCUMENT_SCANNER must be 'defender' or 'clamd' in production")
if FORTUNEX["DOCUMENT_STORAGE"] != "azure":
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("DOCUMENT_STORAGE must be 'azure' in production")
