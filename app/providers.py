"""Speech services: STT (Groq Whisper) and TTS (browser or local Piper). The LLM lives in agent.py (LangChain)."""
import asyncio
import os
import tempfile

import httpx

from .config import settings

GROQ = "https://api.groq.com/openai/v1"
_http = httpx.AsyncClient(timeout=30)


async def transcribe(wav: bytes) -> str:
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not set")
    r = await _http.post(
        f"{GROQ}/audio/transcriptions", headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        files={"file": ("audio.wav", wav, "audio/wav")},
        data={"model": settings.stt_model, "language": "en", "temperature": "0"})
    r.raise_for_status()
    return r.json().get("text", "").strip()


class BrowserTTS:
    """No server audio; the browser speaks the text with speechSynthesis."""
    async def synth(self, text: str) -> bytes | None:
        return None


class PiperTTS:
    """Local neural TTS via the `piper` CLI (pip install piper-tts + a downloaded .onnx voice)."""
    async def synth(self, text: str) -> bytes | None:
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            proc = await asyncio.create_subprocess_exec(
                "piper", "--model", settings.piper_model, "--output_file", path,
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            await proc.communicate(text.encode())
            with open(path, "rb") as f:
                return f.read()
        finally:
            os.unlink(path)


def make_tts():
    return PiperTTS() if settings.tts_provider == "piper" else BrowserTTS()
