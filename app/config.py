import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
    llm_fallback_model: str = os.getenv("LLM_FALLBACK_MODEL", "llama-3.1-8b-instant")
    stt_model: str = os.getenv("STT_MODEL", "whisper-large-v3-turbo")
    tts_provider: str = os.getenv("TTS_PROVIDER", "browser")
    piper_model: str = os.getenv("PIPER_MODEL", "")
    clinic_name: str = os.getenv("CLINIC_NAME", "Greenfield Family Clinic")
    db_path: str = os.getenv("DB_PATH", str(ROOT / "clinic.db"))


settings = Settings()
