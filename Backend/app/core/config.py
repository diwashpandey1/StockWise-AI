import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")

RAW_DATA_DIR = ROOT_DIR / "Data" / "raw"
PROCESSED_DATA_DIR = ROOT_DIR / "Data" / "processed"
MODELS_DIR = ROOT_DIR / "ml" / "models"

_db_path = Path(os.getenv("DB_PATH", str(ROOT_DIR / "Data" / "Stockwise.db")))
DB_PATH = _db_path if _db_path.is_absolute() else (BACKEND_DIR / _db_path).resolve()

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
