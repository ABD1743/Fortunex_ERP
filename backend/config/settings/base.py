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
    "django.contrib.auth",  # needed by AbstractBaseUser; Fortunex RBAC lives in access
    "django.contrib.postgres",  # trigram lookups (party duplicate check)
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
    "fortunex.platform.documents",
    "fortunex.platform.rules",
    "fortunex.platform.ai",
    "fortunex.platform.access",
    # Business modules
    "fortunex.modules.masters",
    "fortunex.modules.hr",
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
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # form fields only; uploaded files are streamed to disk
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024  # larger uploads are spooled to a temporary file
DATA_UPLOAD_MAX_NUMBER_FILES = 20

# --- Microsoft Entra ID (single sign-on) ----------------------------------------------------------
ENTRA_TENANT_ID = env.str("ENTRA_TENANT_ID")
# Accepted "aud" values: the API's application ID URI and/or client id.
ENTRA_API_AUDIENCES: list[str] = env.list("ENTRA_API_AUDIENCES")
ENTRA_AUTHORITY_HOST = env.str("ENTRA_AUTHORITY_HOST", "https://login.microsoftonline.com")
ENTRA_REQUIRED_SCOPE = env.str("ENTRA_REQUIRED_SCOPE", "access_as_user")
ENTRA_JWKS_CACHE_SECONDS = env.int("ENTRA_JWKS_CACHE_SECONDS", 3600)

# --- Sign-in with employee ID and password ---------------------------------------------------------
# Rules for a password a person chooses. The length does the work; see password_sign_in.py.
AUTH_PASSWORD_VALIDATORS: list[dict[str, Any]] = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("sign_in_name", "email", "display_name")},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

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
    "DEFAULT_THROTTLE_RATES": {
        "user": env.str("API_USER_RATE", "1200/min"),
        # Per address, and a whole office shares one. The lock per login stops guessing.
        "sign_in": env.str("API_SIGN_IN_RATE", "120/min"),
    },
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
        "DelegationStatusEnum": "fortunex.platform.access.api.serializers.DELEGATION_STATUS_CHOICES",
        "NotificationCategoryEnum": "fortunex.platform.notifications.models.CATEGORY_CHOICES",
        "NotificationChannelEnum": "fortunex.platform.notifications.models.CHANNEL_CHOICES",
        "NotificationDeliveryStatusEnum": "fortunex.platform.notifications.models.DELIVERY_STATUS_CHOICES",
        "DocumentSourceEnum": "fortunex.platform.documents.models.SOURCE_CHOICES",
        "IntakeOutcomeEnum": "fortunex.platform.documents.models.OUTCOME_CHOICES",
        "ScanStatusEnum": "fortunex.platform.documents.models.SCAN_STATUS_CHOICES",
        "TextStatusEnum": "fortunex.platform.documents.models.TEXT_STATUS_CHOICES",
        "DocumentVersionStatusEnum": "fortunex.platform.documents.models.VERSION_STATUS_CHOICES",
        "PartyRoleEnum": "fortunex.modules.masters.models.ROLE_CHOICES",
        "PartyStatusEnum": "fortunex.modules.masters.models.PARTY_STATUS_CHOICES",
        "PartyManualStatusEnum": "fortunex.modules.masters.models.MANUAL_STATUS_CHOICES",
        "BusinessScopeEnum": "fortunex.modules.masters.models.SCOPE_CHOICES",
        "AddressTypeEnum": "fortunex.modules.masters.models.ADDRESS_TYPE_CHOICES",
        "CertificationTypeEnum": "fortunex.modules.masters.models.CERTIFICATION_CHOICES",
        "SeasonTypeEnum": "fortunex.modules.masters.models.SEASON_TYPE_CHOICES",
        "RateTypeEnum": "fortunex.modules.masters.models.RATE_TYPE_CHOICES",
        "DocumentStatusEnum": "fortunex.platform.documents.models.DOCUMENT_STATUS_CHOICES",
        "TypeSourceEnum": "fortunex.platform.documents.models.TYPE_SOURCE_CHOICES",
        "DocumentStageEnum": "fortunex.platform.documents.models.STAGE_CHOICES",
        "DocumentJobStatusEnum": "fortunex.platform.documents.models.JOB_STATUS_CHOICES",
        "FileKindEnum": "fortunex.platform.documents.models.FILE_KIND_CHOICES",
        "AiRunStatusEnum": "fortunex.platform.ai.models.RUN_STATUS_CHOICES",
        "AiDraftStatusEnum": "fortunex.platform.ai.models.DRAFT_STATUS_CHOICES",
        "AiEngineEnum": "fortunex.platform.ai.models.ENGINE_CHOICES",
        "AiTypeSourceEnum": "fortunex.platform.ai.models.TYPE_SOURCE_CHOICES",
        "AiBandEnum": "fortunex.platform.ai.models.BAND_CHOICES",
        "AiLevelEnum": "fortunex.platform.ai.models.LEVEL_CHOICES",
        "AiChangeOpEnum": "fortunex.platform.ai.api.serializers.CHANGE_OP_CHOICES",
        "EmployeeSignInEnum": "fortunex.modules.hr.api.serializers.SIGN_IN_CHOICES",
        "RuleSeverityEnum": "fortunex.platform.rules.api.serializers.SEVERITY_CHOICES",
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
    # Sign-in with employee ID and password beside Microsoft Entra ID.
    "PASSWORD_SIGN_IN": env.bool("PASSWORD_SIGN_IN", False),
    # A first password, handed out by an administrator, runs out after this many days.
    "FIRST_PASSWORD_DAYS": env.int("FIRST_PASSWORD_DAYS", 14),
    # A session ends after this long without use, and at the latest after this many hours.
    "SIGN_IN_IDLE_MINUTES": env.int("SIGN_IN_IDLE_MINUTES", 120),
    "SIGN_IN_MAX_HOURS": env.int("SIGN_IN_MAX_HOURS", 12),
    # Fernet keys for encrypted columns such as bank account numbers: newest first, comma separated.
    # Empty: such values can be neither stored nor shown.
    "FIELD_ENCRYPTION_KEYS": env.list("FIELD_ENCRYPTION_KEYS", []),
    # How many future monthly partitions of audit.audit_log must always exist.
    "AUDIT_PARTITIONS_AHEAD": env.int("AUDIT_PARTITIONS_AHEAD", 3),
    # Header the web/mobile clients send to choose the active selling entity.
    "COMPANY_HEADER": "HTTP_X_COMPANY_ID",
    # Local time at which a business day ends; SOP deadlines ("Day 1") fall due then.
    "BUSINESS_DAY_END": env.str("BUSINESS_DAY_END", "18:00"),
    # Dotted path of the ApproverDirectory that finds approvers by role, team and stand-in.
    "APPROVER_DIRECTORY": env.str(
        "APPROVER_DIRECTORY", "fortunex.platform.access.directory.AccessApproverDirectory"
    ),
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
    # Documents: where files are kept ("local" folder for development, "azure" Blob storage).
    "DOCUMENT_STORAGE": env.str("DOCUMENT_STORAGE", "local"),
    "DOCUMENT_LOCAL_ROOT": env.str("DOCUMENT_LOCAL_ROOT", ""),
    "DOCUMENT_STORAGE_ACCOUNT_URL": env.str("DOCUMENT_STORAGE_ACCOUNT_URL", ""),
    "DOCUMENT_CONTAINER": env.str("DOCUMENT_CONTAINER", "documents"),
    # Malware scanner: "defender" (Defender for Storage), "clamd" or "none" (development only).
    "DOCUMENT_SCANNER": env.str("DOCUMENT_SCANNER", "none"),
    "CLAMD_HOST": env.str("CLAMD_HOST", "localhost"),
    "CLAMD_PORT": env.int("CLAMD_PORT", 3310),
    # OCR for images and scanned pages: "azure" (Document Intelligence) or "none".
    "DOCUMENT_OCR": env.str("DOCUMENT_OCR", "none"),
    "DOCUMENT_OCR_ENDPOINT": env.str("DOCUMENT_OCR_ENDPOINT", ""),
    # Largest accepted file, in MB.
    "DOCUMENT_MAX_FILE_MB": env.int("DOCUMENT_MAX_FILE_MB", 100),
    # Largest upload request (all files together), in MB: bounds the API container's temporary disk.
    "DOCUMENT_MAX_REQUEST_MB": env.int("DOCUMENT_MAX_REQUEST_MB", 250),
    # Shared mailboxes read for attachments: "mailbox@domain=COMPANY_CODE,…"; empty: off.
    "DOCUMENT_MAILBOXES": env.str("DOCUMENT_MAILBOXES", ""),
    # AI Platform Core: model provider ("none" or "gemini"). With "none" every AI step reports
    # ai_unavailable; fixed-layout readers and people carry on (AI-native architecture §4.8).
    "AI_PROVIDER": env.str("AI_PROVIDER", "none"),
    "AI_GEMINI_API_KEY": env.str("AI_GEMINI_API_KEY", ""),
    "AI_GEMINI_MODEL": env.str("AI_GEMINI_MODEL", "gemini-2.5-flash"),
    "AI_GEMINI_ENDPOINT": env.str("AI_GEMINI_ENDPOINT", "https://generativelanguage.googleapis.com"),
    "AI_TIMEOUT_SECONDS": env.int("AI_TIMEOUT_SECONDS", 120),
    # Characters of document text sent in one call at most.
    "AI_MAX_INPUT_CHARS": env.int("AI_MAX_INPUT_CHARS", 120000),
    # Default monthly budget per company (USD) when ai.company_setting has none.
    "AI_MONTHLY_BUDGET_USD": env.str("AI_MONTHLY_BUDGET_USD", "100"),
    # Prices per million tokens (USD), for ai.invocation.cost_usd and the budget.
    "AI_PRICE_PER_MTOK_IN": env.str("AI_PRICE_PER_MTOK_IN", "0.30"),
    "AI_PRICE_PER_MTOK_OUT": env.str("AI_PRICE_PER_MTOK_OUT", "2.50"),
}
