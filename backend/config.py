import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def settings():
    return {
        "YDB_ENDPOINT": os.getenv("YDB_ENDPOINT"),
        "YDB_DATABASE": os.getenv("YDB_DATABASE"),
        "STATIC_BASE_URL": (os.getenv("STATIC_BASE_URL") or "/static").rstrip("/"),
    }
