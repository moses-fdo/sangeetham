from __future__ import annotations

import os
import secrets
import socket
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
if getattr(sys, "frozen", False):
    _BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    _EXE_DIR = Path(sys.executable).resolve().parent
    USER_ASSETS_DIR = _EXE_DIR
    DATA_DIR = Path(os.environ.get("SANGEETHAM_DATA_DIR", str(_EXE_DIR / "data")))
    FRONTEND_DIST = _BUNDLE_ROOT / "frontend" / "dist"
else:
    USER_ASSETS_DIR = PROJECT_ROOT
    DATA_DIR = Path(os.environ.get("SANGEETHAM_DATA_DIR", str(BASE_DIR / "data")))
    FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
DB_PATH = Path(os.environ.get("SANGEETHAM_DB_PATH", str(DATA_DIR / "sangeetham.db")))

HOST = os.environ.get("SANGEETHAM_HOST", "0.0.0.0")
PORT = int(os.environ.get("SANGEETHAM_PORT", "8000"))

ALLOWED_MODES = ("song", "bible", "standby")
ALLOWED_CONTROL_LEVELS = ("auto", "semi_auto", "manual")
ALLOWED_DISPLAY_STATES = ("active", "blank", "logo", "pairing")
ALLOWED_AUDIO_SOURCES = ("lead", "backup", "pastor")
ALLOWED_DISPLAY_LANG_MODES = ("ta", "tanglish", "bilingual")


def generate_session_code(length: int = 6) -> str:
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def get_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.1)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"
