import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")

RAW_DATA_DIR = ROOT_DIR / "Data" / "raw"
PROCESSED_DATA_DIR = ROOT_DIR / "Data" / "processed"
MODELS_DIR = ROOT_DIR / "ml" / "models"

DEMO_PROCESSED_DIR = Path(os.getenv("DEMO_PROCESSED_DIR", str(PROCESSED_DATA_DIR)))
if not DEMO_PROCESSED_DIR.is_absolute():
    DEMO_PROCESSED_DIR = (BACKEND_DIR / DEMO_PROCESSED_DIR).resolve()

DEMO_MODELS_DIR = Path(os.getenv("DEMO_MODELS_DIR", str(MODELS_DIR)))
if not DEMO_MODELS_DIR.is_absolute():
    DEMO_MODELS_DIR = (BACKEND_DIR / DEMO_MODELS_DIR).resolve()

_tenants_dir = Path(os.getenv("TENANTS_DIR", str(ROOT_DIR / "Data" / "tenants")))
TENANTS_DIR = _tenants_dir if _tenants_dir.is_absolute() else (BACKEND_DIR / _tenants_dir).resolve()

def resolve_service_account_path(raw: str | Path | None) -> Path | None:
    """Normalize FIREBASE_SERVICE_ACCOUNT_PATH without joining absolute paths under BACKEND_DIR."""
    if raw is None:
        return None
    text = str(raw).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1].strip()
    if not text:
        return None
    expanded = os.path.expanduser(text)
    candidate = Path(expanded)
    if candidate.is_absolute() or expanded.startswith("/"):
        return candidate
    relative = (BACKEND_DIR / candidate).resolve()
    # Render secret files live at /etc/secrets/<name>; tolerate a missing leading slash.
    if not relative.exists() and expanded.replace("\\", "/").startswith("etc/secrets/"):
        return Path("/" + expanded.replace("\\", "/"))
    return relative


FIREBASE_SERVICE_ACCOUNT_JSON = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip() or None

FIREBASE_SERVICE_ACCOUNT_PATH = resolve_service_account_path(os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH"))

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
MAX_UPLOAD_ROWS = int(os.getenv("MAX_UPLOAD_ROWS", "250000"))

_db_path = Path(os.getenv("DB_PATH", str(ROOT_DIR / "Data" / "Stockwise.db")))
DB_PATH = _db_path if _db_path.is_absolute() else (BACKEND_DIR / _db_path).resolve()

PRODUCTION_ALLOWED_ORIGINS = (
    "https://ai-stockwise.web.app",
    "https://ai-stockwise.firebaseapp.com",
)

DEFAULT_ALLOWED_ORIGINS = (
    *PRODUCTION_ALLOWED_ORIGINS,
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


def parse_allowed_origins(raw: str | None) -> list[str]:
    """Parse comma-separated origins, keeping explicit production origins allowed.

    If a deployment sets ALLOWED_ORIGINS/CORS_ORIGINS to a localhost-only value
    (e.g. 'http://localhost:5173'), merge in PRODUCTION_ALLOWED_ORIGINS unless
    the wildcard '*' is explicitly configured.
    """
    if raw is None or not raw.strip():
        return list(DEFAULT_ALLOWED_ORIGINS)
    origins = [
        origin.strip().rstrip("/") if origin.strip() != "*" else "*"
        for origin in raw.split(",")
        if origin.strip()
    ]
    if not origins:
        return list(DEFAULT_ALLOWED_ORIGINS)
    if "*" in origins:
        return origins
    for required in PRODUCTION_ALLOWED_ORIGINS:
        if required not in origins:
            origins.append(required)
    return origins


_raw_allowed_origins = os.getenv("ALLOWED_ORIGINS")
if _raw_allowed_origins is None or not _raw_allowed_origins.strip():
    _raw_allowed_origins = os.getenv("CORS_ORIGINS")

ALLOWED_ORIGINS = parse_allowed_origins(_raw_allowed_origins)
CORS_ORIGINS = ALLOWED_ORIGINS

ADMIN_UIDS: set[str] = {
    uid.strip()
    for uid in os.getenv("ADMIN_UIDS", "").split(",")
    if uid.strip()
}

COMPUTE_COOLDOWN_SECONDS = int(os.getenv("COMPUTE_COOLDOWN_SECONDS", "3600"))
