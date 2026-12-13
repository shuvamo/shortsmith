import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
SECRET_KEY = os.getenv("SECRET_KEY", "")
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
ALLOW_SIGNUP = os.getenv("ALLOW_SIGNUP", "true").lower() == "true"
ADSENSE_CLIENT = os.getenv("ADSENSE_CLIENT", "").strip()
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "you@example.com")

TEXT_MODEL = os.getenv("TEXT_MODEL", "gemini-3.8-flash")
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "gemini-nano-banana-2.1")
TTS_MODEL = os.getenv("TTS_MODEL", "gemini-3.8-flash-tts")

MAX_PENDING = int(os.getenv("MAX_PENDING_PER_USER", "3"))
MAX_UPLOADS_PER_DAY = int(os.getenv("MAX_UPLOADS_PER_USER_PER_DAY", "5"))

if len(SECRET_KEY) < 32:
    raise RuntimeError("Set SECRET_KEY in .env to a random string of at least 32 characters.")
