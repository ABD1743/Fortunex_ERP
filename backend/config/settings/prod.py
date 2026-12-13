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

# AI: a configured provider needs its key (from Key Vault); an unknown provider name is a typo.
if FORTUNEX["AI_PROVIDER"] not in ("none", "gemini"):
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("AI_PROVIDER must be 'none' or 'gemini'")
if FORTUNEX["AI_PROVIDER"] == "gemini" and not FORTUNEX["AI_GEMINI_API_KEY"]:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("AI_PROVIDER 'gemini' needs AI_GEMINI_API_KEY")

# Encrypted columns (bank account numbers) need a key from Key Vault.
if not FORTUNEX["FIELD_ENCRYPTION_KEYS"]:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("FIELD_ENCRYPTION_KEYS is required in production")
