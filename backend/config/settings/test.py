"""Automated tests. Needs a PostgreSQL server (CI provides one; locally see backend/README.md).

Entra values are fixed test values: token validation is exercised with locally generated keys.
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-secret")
os.environ.setdefault("FIELD_ENCRYPTION_KEYS", "dGVzdC1vbmx5LWtleS1ub3Qtc2VjcmV0LTMyYnl0ZXM=")
os.environ.setdefault("DB_USER", "postgres")
os.environ.setdefault("DB_PASSWORD", "postgres")
os.environ.setdefault("DB_SSLMODE", "disable")
os.environ.setdefault("ENTRA_TENANT_ID", "11111111-1111-1111-1111-111111111111")
os.environ.setdefault("ENTRA_API_AUDIENCES", "api://fortunex-erp-test")

from .base import *

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
DATABASES["default"]["NAME"] = env.str("DB_NAME", "fortunex_test")
DATABASES["default"]["CONN_MAX_AGE"] = 0
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = []
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
FORTUNEX["PASSWORD_SIGN_IN"] = True
LOGGING["root"]["level"] = "WARNING"
