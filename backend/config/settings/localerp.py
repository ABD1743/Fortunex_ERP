"""The real ERP on one PC (docs/modules/people-and-sign-in.md), until it has its server.

The database of ``backend/.env``, production's settings for the API (no DEBUG, limits on), and
sign-in with employee ID and password. The API connects as ``fx_local_app``, a role like production's
``fx_app``: it owns nothing and cannot bypass row-level security. Only this computer reaches it.
"""

import os
from pathlib import Path

from config.env import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

from localerp import config as local  # noqa: E402

from .base import *  # noqa: E402

DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
INSTALLED_APPS = [*INSTALLED_APPS, "localerp"]

DATABASES["default"]["OPTIONS"]["sslmode"] = env.str("DB_SSLMODE", "prefer")
if os.environ.get("LOCAL_ERP_PROCESS") == "api":  # set by run_local_erp for the web API
    DATABASES["default"]["USER"] = local.API_ROLE
    DATABASES["default"]["PASSWORD"] = local.API_PASSWORD_FILE.read_text(encoding="utf-8").strip()

FORTUNEX = {
    **FORTUNEX,
    "PASSWORD_SIGN_IN": True,
    "DOCUMENT_STORAGE": "local",
    "DOCUMENT_LOCAL_ROOT": str(local.DIR / "documents"),
    "WEB_BASE_URL": f"http://localhost:{local.WEB_PORT}",
}
