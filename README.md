# Clinic Voice Agent

A real-time voice receptionist that books, finds, and cancels clinic appointments and answers FAQs.
Runs on free tiers: Groq (Whisper STT + Llama LLM), browser/Piper TTS, SQLite.

```
Browser (Silero VAD, mic) --WAV utterance--> FastAPI /ws/call
   ^                                           STT (Groq Whisper) -> Agent (Llama + tools) -> TTS
   '--- reply text/audio, metrics <------------'                          |
                              interrupt msg cancels in-flight turn   scheduling.py -> SQLite
```

## Run
```bash
python -m venv .venv && .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env        # add your free GROQ_API_KEY from console.groq.com
uvicorn app.main:app --reload
```
Open http://localhost:8000 in Chrome, click **Start call**, and allow the microphone. Use headphones.

## Test
```bash
pytest -q
```

## Design notes
- **LLM never touches the DB.** It calls typed tools; `scheduling.py` enforces hours, lunch, past dates, ownership checks.
- **No double-booking**: partial unique index `(doctor_id, slot_start) WHERE status='booked'`.
- **Confirm before booking**: `book_appointment` rejects calls unless `confirmed=true`; the prompt requires a verbal "yes".
- **Barge-in**: browser VAD detects speech, stops playback, and sends `interrupt`; the server cancels the running turn and rolls back unfinished history.
- **LLM fallback chain**: primary model, retry on 5xx, then fallback model on 429/400.
- **Emergency guardrail**: keyword check short-circuits to an emergency message, no LLM involved.
- **Per-turn latency** (STT / LLM / TTS) is logged and shown in the UI.

## Optional: Piper TTS
`pip install piper-tts`, download a voice `.onnx` + `.json`, then set `TTS_PROVIDER=piper` and `PIPER_MODEL=/path/voice.onnx`.

## Notes
- The browser loads Silero VAD and ONNX runtime from jsDelivr (pinned versions); no build step.
- Free-tier limits and model names change; update `LLM_MODEL` in `.env` if Groq retires one.
- Next steps: Postgres + Redis locks, RAG for large FAQs, Twilio phone line, admin dashboard, eval harness.
