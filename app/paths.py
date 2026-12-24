"""Filesystem layout for BrandDesk AI."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
WEB_DIR = APP_DIR / "web"
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
LOGS_DIR = ROOT / "logs"

for _d in (CONFIG_DIR, DATA_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

PROVIDERS_FILE = CONFIG_DIR / "providers.json"
COMPANY_FILE = CONFIG_DIR / "company.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
SECRET_FILE = CONFIG_DIR / ".masterkey"
VAULT_FILE = DATA_DIR / "accounts.vault"
DB_FILE = DATA_DIR / "branddesk.db"
LOG_FILE = LOGS_DIR / "branddesk.log"
