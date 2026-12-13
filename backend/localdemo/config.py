"""Fixed names of the local demo (framework-free); ``config.settings.localdemo`` uses them."""

from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "var" / "localdemo"  # gitignored
DATABASE = "fortunex_demo"
API_ROLE = "fx_demo_app"
API_PASSWORD_FILE = DIR / "api-role.key"
FIELD_KEY_FILE = DIR / "field.key"  # encrypts the demo's bank account numbers
API_PORT = 8000
WEB_PORT = 5173
