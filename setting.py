import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(env_path: Path) -> None:
    """Lightweight .env loader (no external dependency required)."""
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


_load_dotenv(BASE_DIR / ".env")

# Never hard-code real keys. Put OPENWEATHER_API_KEY in your local .env file.
API_KEY = os.environ.get("OPENWEATHER_API_KEY", "").strip()

# If SECRET_KEY is not set, a random one is generated for this run only
# (flash messages/sessions reset on restart). Set it in .env for stable sessions.
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

# Database backend: "auto" (try MySQL, fall back to SQLite), "mysql", or "sqlite"
DB_BACKEND = os.environ.get("DB_BACKEND", "auto").strip().lower()

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "weather_system"),
}

SQLITE_PATH = os.environ.get("SQLITE_PATH", str(BASE_DIR / "weather_system.db"))

# Set FLASK_DEBUG=1 in .env for local development only.
DEBUG = os.environ.get("FLASK_DEBUG", "0").strip().lower() in ("1", "true", "yes")
