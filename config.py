import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = Path(
    os.environ.get("NUSYNTH_ENV_FILE", BASE_DIR / "nusynthtech-inventory.env")
).expanduser()
if not ENV_FILE.is_absolute():
    ENV_FILE = BASE_DIR / ENV_FILE
load_dotenv(ENV_FILE, override=False)

OUTPUT_DIR = Path(
    os.environ.get("NUSYNTH_OUTPUT_DIR", BASE_DIR / "outputs")
).expanduser()
CACHE_DIR = Path(
    os.environ.get("GROQ_CACHE_DIR", BASE_DIR / "cache_groq")
).expanduser()
if not OUTPUT_DIR.is_absolute():
    OUTPUT_DIR = BASE_DIR / OUTPUT_DIR
if not CACHE_DIR.is_absolute():
    CACHE_DIR = BASE_DIR / CACHE_DIR
DEFAULT_MODEL = (
    os.environ.get("GROQ_MODEL", "").strip() or "openai/gpt-oss-20b"
)


def today_str() -> str:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
