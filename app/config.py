import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DRESSME_DATA_DIR", ROOT / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "dressme.db"

MODEL = os.getenv("DRESSME_MODEL", "claude-haiku-5-5")
DEFAULT_CITY = os.getenv("DEFAULT_CITY", "")
TEMP_UNIT = os.getenv("TEMP_UNIT", "fahrenheit")  # "fahrenheit" or "celsius"
# When set, every page and API call requires this password (any username).
PASSWORD = os.getenv("DRESSME_PASSWORD", "")
# Cut each uploaded piece out and put it on a plain white background (runs locally via rembg).
REMOVE_BG = os.getenv("DRESSME_REMOVE_BG", "1").lower() not in ("0", "false", "no", "off")
BG_MODEL = os.getenv("DRESSME_BG_MODEL", "isnet-general-use")

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
