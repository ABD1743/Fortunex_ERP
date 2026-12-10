"""Settings shared by every environment.

Environment-specific modules (dev, test, prod) import everything from here and override
only what differs. Secrets are never defaulted here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from config.env import Env

BASE_DIR = Path(__file__).resolve().parent.parent.parent
env = Env()

# --- Core -----------------------------------------------------------------------------------------
SECRET_KEY = env.str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",  # needed by AbstractBaseUser; Fortunex RBAC lives in identity
    "rest_framework",
    "drf_spectacular",
    # Shared kernel and platform
    "fortunex.shared_kernel",
    "fortunex.platform.tenancy",
    "fortunex.platform.identity",
    "fortunex.platform.audit",
    "fortunex.platform.observability",
    "fortunex.platform.approvals",
    "fortunex.platform.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "fortunex.platform.observability.middleware.CorrelationIdMiddleware",
    "django.middleware.common.CommonMiddleware",
    "fortunex.platform.identity.middleware.RequestContextMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
AUTH_USER_MODEL = "identity.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"  # Fortunex models declare UUIDv7 keys explicitly

TEMPLATES: list[dict[str, object]] = []  # API only; document templates live in Document Automation

# --- Database -------------------------------------------------------------------------------------
# PostgreSQL is the only supported database: the design relies on schemas, row-level security,
# partitioning and jsonb. Migrations run with the fx_migrator role, the API with fx_app (NOBYPASSRLS).
DATABASES: dict[str, dict[str, Any]] = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.str("DB_NAME", "fortunex"),
        "USER": env.str("DB_USER"),
        "PASSWORD": env.str("DB_PASSWORD"),
        "HOST": env.str("DB_HOST", "localhost"),
        "PORT": env.int("DB_PORT", 5432),
        "CONN_MAX_AGE": env.int("DB_CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "sslmode": env.str("DB_SSLMODE", "require"),
            "application_name": env.str("DB_APPLICATION_NAME", "fortunex-api"),
        },
    }
}

# --- Internationalisation -------------------------------------------------------------------------
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"  # stored in UTC; displayed in the location's time zone
USE_I18N = True
USE_TZ = True

# --- Security -------------------------------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # large files go straight to Blob storage via SAS

# --- Microsoft Entra ID (single sign-on) ----------------------------------------------------------
ENTRA_TENANT_ID = env.str("ENTRA_TENANT_ID")
# Accepted "aud" values: the API's application ID URI and/or client id.
ENTRA_API_AUDIENCES: list[str] = env.list("ENTRA_API_AUDIENCES")
ENTRA_AUTHORITY_HOST = env.str("ENTRA_AUTHORITY_HOST", "https://login.microsoftonline.com")
ENTRA_REQUIRED_SCOPE = env.str("ENTRA_REQUIRED_SCOPE", "access_as_user")
ENTRA_JWKS_CACHE_SECONDS = env.int("ENTRA_JWKS_CACHE_SECONDS", 3600)

# --- Django REST framework ------------------------------------------------------------------------
REST_FRAMEWORK: dict[str, Any] = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "fortunex.platform.identity.api.authentication.RequestContextAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "fortunex.shared_kernel.api.pagination.StandardPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "fortunex.shared_kernel.api.exceptions.problem_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": env.str("API_USER_RATE", "1200/min")},
    "UNAUTHENTICATED_USER": None,
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

SPECTACULAR_SETTINGS: dict[str, Any] = {
    "TITLE": "Fortunex ERP API",
    "DESCRIPTION": "API-first backend of Fortunex ERP. All business endpoints live under /api/v1.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAuthenticated"],
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v[0-9]+",
    "ENUM_NAME_OVERRIDES": {
        "ApprovalRequestStatusEnum": "fortunex.platform.approvals.models.REQUEST_STATUS_CHOICES",
        "ApprovalStepStatusEnum": "fortunex.platform.approvals.models.STEP_STATUS_CHOICES",
        "ApproverScopeEnum": "fortunex.platform.approvals.models.APPROVER_SCOPE_CHOICES",
        "ApproverTypeEnum": "fortunex.platform.approvals.models.APPROVER_TYPE_CHOICES",
        "ApproverSourceEnum": "fortunex.platform.approvals.models.APPROVER_SOURCE_CHOICES",
        "ApprovalActionTypeEnum": "fortunex.platform.approvals.models.ACTION_TYPE_CHOICES",
        "NotificationCategoryEnum": "fortunex.platform.notifications.models.CATEGORY_CHOICES",
        "NotificationChannelEnum": "fortunex.platform.notifications.models.CHANNEL_CHOICES",
        "NotificationDeliveryStatusEnum": "fortunex.platform.notifications.models.DELIVERY_STATUS_CHOICES",
    },
}

# --- Logging (JSON to stdout; collected by Azure Monitor) -----------------------------------------
LOG_LEVEL = env.str("LOG_LEVEL", "INFO")
LOGGING: dict[str, Any] = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "context": {"()": "fortunex.platform.observability.logging.RequestContextFilter"},
    },
    "formatters": {
        "json": {"()": "fortunex.platform.observability.logging.JsonFormatter"},
    },
    "handlers": {
        "stdout": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["context"]},
    },
    "root": {"handlers": ["stdout"], "level": LOG_LEVEL},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
        "django.security": {"level": "INFO"},
    },
}

# --- Fortunex platform ----------------------------------------------------------------------------
FORTUNEX: dict[str, Any] = {
    # How many future monthly partitions of audit.audit_log must always exist.
    "AUDIT_PARTITIONS_AHEAD": env.int("AUDIT_PARTITIONS_AHEAD", 3),
    # Header the web/mobile clients send to choose the active selling entity.
    "COMPANY_HEADER": "HTTP_X_COMPANY_ID",
    # Local time at which a business day ends; SOP deadlines ("Day 1") fall due then.
    "BUSINESS_DAY_END": env.str("BUSINESS_DAY_END", "18:00"),
    # Dotted path of the ApproverDirectory that finds users by role (Role & Data Scope module).
    # Empty: only approval steps assigned to a named user can be resolved.
    "APPROVER_DIRECTORY": env.str("APPROVER_DIRECTORY", ""),
    # Steps handled per run of process_approval_deadlines.
    "APPROVAL_DEADLINE_BATCH": env.int("APPROVAL_DEADLINE_BATCH", 500),
    # Dotted path of the e-mail sender (notifications). Empty: in-app notifications only.
    "EMAIL_SENDER": env.str("EMAIL_SENDER", ""),
    # Shared mailbox that notification e-mails are sent from (Graph sender).
    "NOTIFY_MAILBOX": env.str("NOTIFY_MAILBOX", ""),
    # Web app address used for links in e-mails.
    "WEB_BASE_URL": env.str("WEB_BASE_URL", "http://localhost:5173"),
    # Deliveries handled per run of dispatch_notifications.
    "NOTIFY_DISPATCH_BATCH": env.int("NOTIFY_DISPATCH_BATCH", 200),
}
