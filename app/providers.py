"""External services behind small interfaces: STT (Groq Whisper), LLM (Groq Llama), TTS."""
import asyncio
import logging
import os
import tempfile

import httpx

from .config import settings

log = logging.getLogger("providers")
GROQ = "https://api.groq.com/openai/v1"
_http = httpx.AsyncClient(timeout=30)


def _auth() -> dict:
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not set (copy .env.example to .env)")
    return {"Authorization": f"Bearer {settings.groq_api_key}"}


# ---------- STT ----------
async def transcribe(wav: bytes) -> str:
    r = await _http.post(
        f"{GROQ}/audio/transcriptions", headers=_auth(),
        files={"file": ("audio.wav", wav, "audio/wav")},
        data={"model": settings.stt_model, "language": "en", "temperature": "0"})
    r.raise_for_status()
    return r.json().get("text", "").strip()


# ---------- LLM with fallback chain ----------
async def chat(messages: list[dict], tools: list[dict]) -> dict:
    """Try the primary model, then the fallback. Returns the assistant message dict."""
    for model in (settings.llm_model, settings.llm_fallback_model):
        for attempt in range(2):
            r = await _http.post(
                f"{GROQ}/chat/completions", headers=_auth(),
                json={"model": model, "messages": messages, "tools": tools,
                      "tool_choice": "auto", "temperature": 0.3, "max_tokens": 300})
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]
            log.warning("LLM %s -> HTTP %s", model, r.status_code)
            if r.status_code in (500, 502, 503) and attempt == 0:
                await asyncio.sleep(0.5)
                continue
            break  # 429 / 400 (malformed tool call) -> next model
    raise RuntimeError("All LLM models failed")


# ---------- TTS ----------
class BrowserTTS:
    """No server audio; the browser speaks the text with speechSynthesis."""
    async def synth(self, text: str) -> bytes | None:
        return None


class PiperTTS:
    """Local neural TTS via the `piper` CLI (pip install piper-tts + download a .onnx voice)."""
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
