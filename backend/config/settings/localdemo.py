"""Local demo on one PC (docs/modules/local-demo.md): its own database, people and sign-in.

Uses the PostgreSQL login of ``backend/.env`` to create and work the demo database. The API itself
connects as ``fx_demo_app``, a role like production's ``fx_app``: it owns nothing and cannot bypass
row-level security, so the demo separates companies in the database as production does.
"""

import os

from localdemo import config as demo

from .dev import *

INSTALLED_APPS = [*INSTALLED_APPS, "localdemo"]
ROOT_URLCONF = "config.urls_localdemo"

DATABASES["default"]["NAME"] = demo.DATABASE
if os.environ.get("LOCAL_DEMO_PROCESS") == "api":  # set by run_local_demo for the web API
    DATABASES["default"]["USER"] = demo.API_ROLE
    DATABASES["default"]["PASSWORD"] = demo.API_PASSWORD_FILE.read_text(encoding="utf-8").strip()

# The API's normal Entra validator, with the issuer on this PC instead of Microsoft's.
ENTRA_AUTHORITY_HOST = f"http://127.0.0.1:{demo.API_PORT}/localdemo/entra"
ENTRA_TENANT_ID = "00000000-0000-4000-8000-00000000de30"
ENTRA_API_AUDIENCES = ["api://fortunex-erp-local-demo"]
ENTRA_REQUIRED_SCOPE = "access_as_user"

FORTUNEX = {
    **FORTUNEX,
    "APPROVER_DIRECTORY": "localdemo.access.DemoApproverDirectory",
    "DOCUMENT_STORAGE": "local",
    "DOCUMENT_LOCAL_ROOT": str(demo.DIR / "documents"),
    "FIELD_ENCRYPTION_KEYS": (
        [demo.FIELD_KEY_FILE.read_text(encoding="utf-8").strip()] if demo.FIELD_KEY_FILE.is_file() else []
    ),
    "EMAIL_SENDER": "",  # a demo sends no e-mail
    "DOCUMENT_MAILBOXES": "",  # and reads no mailbox
    "WEB_BASE_URL": f"http://localhost:{demo.WEB_PORT}",
}
