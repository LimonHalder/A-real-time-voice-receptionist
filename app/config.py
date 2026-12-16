import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent


def _int(name: str, default: int) -> int:
    return int(os.getenv(name) or default)


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL") or "openai/gpt-oss-120b"
    llm_fallback_model: str = os.getenv("LLM_FALLBACK_MODEL") or "openai/gpt-oss-20b"
    stt_model: str = os.getenv("STT_MODEL") or "whisper-large-v3-turbo"
    tts_provider: str = os.getenv("TTS_PROVIDER") or "browser"
    piper_model: str = os.getenv("PIPER_MODEL", "")
    clinic_name: str = os.getenv("CLINIC_NAME") or "Greenfield Family Clinic"

    database_url: str = os.getenv("DATABASE_URL") or "postgresql://clinic:clinic_dev_pw@localhost:5432/clinic"

    jwt_secret: str = os.getenv("JWT_SECRET") or secrets.token_urlsafe(48)  # random if unset (dev only)
    jwt_secret_from_env: bool = bool(os.getenv("JWT_SECRET"))
    access_token_minutes: int = _int("ACCESS_TOKEN_MINUTES", 30)
    refresh_token_days: int = _int("REFRESH_TOKEN_DAYS", 7)
    admin_email: str = os.getenv("ADMIN_EMAIL", "")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "")

    auth_rate_per_min: int = _int("AUTH_RATE_PER_MIN", 10)
    chat_rate_per_min: int = _int("CHAT_RATE_PER_MIN", 20)
    api_rate_per_min: int = _int("API_RATE_PER_MIN", 60)
    max_message_chars: int = _int("MAX_MESSAGE_CHARS", 1000)


settings = Settings()
