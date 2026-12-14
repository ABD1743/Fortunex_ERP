"""Run the real ERP on this PC: API, workers and web app together, until Ctrl+C."""

from __future__ import annotations

from typing import ClassVar

from localdemo.management.commands.run_local_demo import Command as Runner
from localerp import config


class Command(Runner):
    help = "Run the ERP on this PC (API, workers, web app) until Ctrl+C."
    title = "Fortunex ERP"
    prepare = "prepare_local_erp"
    settings_module = "config.settings.localerp"
    place = config
    api_env: ClassVar[dict[str, str]] = {"LOCAL_ERP_PROCESS": "api"}
    web_mode = "localerp"
    web_env: ClassVar[dict[str, str]] = {
        "FX_API_PORT": str(config.API_PORT),
        "FX_WEB_PORT": str(config.WEB_PORT),
        # Variables of the process win over any .env file of the web app.
        "VITE_PASSWORD_SIGN_IN": "true",
        "VITE_ENTRA_CLIENT_ID": "",
        "VITE_API_BASE_URL": "",
    }
