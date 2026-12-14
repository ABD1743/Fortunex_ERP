"""Fixed names of the local ERP (framework-free); ``config.settings.localerp`` uses them."""

from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "var" / "localerp"  # gitignored
API_ROLE = "fx_local_app"
API_PASSWORD_FILE = DIR / "api-role.key"
API_PORT = 8010
WEB_PORT = 5180
