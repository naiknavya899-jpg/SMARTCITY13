import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
from dotenv import load_dotenv

load_dotenv(BASE_DIR / ".env")

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()

UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'smart_city.db'}")

GEE_SERVICE_ACCOUNT = os.getenv("GEE_SERVICE_ACCOUNT", "")
GEE_PRIVATE_KEY_PATH = os.getenv("GEE_PRIVATE_KEY_PATH", "")
GEE_PROJECT_ID = os.getenv("GEE_PROJECT_ID", "")
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")
SMS_MODE = os.getenv("SMS_MODE", "simulation").strip().lower()
MSG91_AUTH_KEY = os.getenv("MSG91_AUTH_KEY", "")
MSG91_TEMPLATE_NEW = os.getenv("MSG91_TEMPLATE_NEW", "")
MSG91_TEMPLATE_PENDING = os.getenv("MSG91_TEMPLATE_PENDING", "")
MSG91_TEMPLATE_IN_PROGRESS = os.getenv("MSG91_TEMPLATE_IN_PROGRESS", "")
MSG91_TEMPLATE_RESOLVED = os.getenv("MSG91_TEMPLATE_RESOLVED", "")
MSG91_TEMPLATE_UPDATE = os.getenv("MSG91_TEMPLATE_UPDATE", "")
MSG91_SENDER_ID = os.getenv("MSG91_SENDER_ID", "")
MSG91_DLT_TEMPLATE_ID = os.getenv("MSG91_DLT_TEMPLATE_ID", "")
MSG91_DLT_APPROVED = os.getenv("MSG91_DLT_APPROVED", "false").strip().lower() == "true"
MSG91_DLT_CONTENT = os.getenv("MSG91_DLT_CONTENT", "")
MSG91_FLOW_CONTENT = os.getenv("MSG91_FLOW_CONTENT", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
_pothole_model_setting = os.getenv("POTHOLE_MODEL_PATH", "").strip()
POTHOLE_MODEL_PATH = (
    str((BASE_DIR / _pothole_model_setting).resolve())
    if _pothole_model_setting and not Path(_pothole_model_setting).is_absolute()
    else _pothole_model_setting or ""
)
POTHOLE_CONFIDENCE = float(os.getenv("POTHOLE_CONFIDENCE", "0.25"))
POTHOLE_IMAGE_MODEL = os.getenv("POTHOLE_IMAGE_MODEL", "gpt-image-2.5-sunburst").strip()
POTHOLE_SMALL_MAX_CM2 = float(os.getenv("POTHOLE_SMALL_MAX_CM2", "100"))
POTHOLE_MEDIUM_MAX_CM2 = float(os.getenv("POTHOLE_MEDIUM_MAX_CM2", "500"))
POTHOLE_LARGE_MAX_CM2 = float(os.getenv("POTHOLE_LARGE_MAX_CM2", "1500"))
POTHOLE_SMALL_MAX_PX2 = float(os.getenv("POTHOLE_SMALL_MAX_PX2", "2500"))
POTHOLE_MEDIUM_MAX_PX2 = float(os.getenv("POTHOLE_MEDIUM_MAX_PX2", "10000"))

DEPARTMENTS = {
    "pothole": "Roads & Infrastructure",
    "garbage": "Sanitation Department",
    "water_leakage": "Water Supply Department",
    "streetlight": "Electrical & Lighting",
    "damaged_road": "Roads & Infrastructure",
    "drainage": "Drainage & Sewage",
    "traffic_signal": "Traffic Management",
    "other": "General Municipal Office",
}

ISSUE_CATEGORIES = list(DEPARTMENTS.keys())


