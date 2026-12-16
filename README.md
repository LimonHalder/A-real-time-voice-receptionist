# Clinic Voice Agent

Voice + text receptionist that books, finds, and cancels clinic appointments.
FastAPI gateway (JWT auth, rate limiting, input guardrails) in front of a LangChain tool-calling agent,
streamed to the browser over SSE, with PostgreSQL for data. Free-tier stack: Groq (Whisper + LLM), browser/Piper TTS.

```
Browser ── HTTPS ──> FastAPI gateway ──────────────────────────────────────────────┐
 login / chat (SSE) / voice (WebSocket)                                             │
   ├─ middleware: request id, access log, security headers                          │
   ├─ rate limiter (per IP on auth, per user on chat)                               ▼
   ├─ JWT auth (Argon2 passwords, access + refresh tokens)         LangChain agent (Groq LLM, fallback model)
   ├─ input guardrails (length, injection, card numbers, emergencies)    │ tools bound to the logged-in user
   └─ SSE stream: start | token | tool | done | error                    ▼
                                                              scheduling.py ──> PostgreSQL
```

## Run (Docker)
```bash
cp .env.example .env     # set GROQ_API_KEY and JWT_SECRET (optionally ADMIN_EMAIL / ADMIN_PASSWORD)
docker compose up --build
```
Open http://localhost:8000, create an account, then type or start a voice call (use headphones).

## Run (local Python, Postgres in Docker)
```bash
docker compose up -d db
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env     # DATABASE_URL already points at localhost:5432
uvicorn app.main:app --reload
```
Terminal-only chat: `python chat_cli.py`. Check your key and model names: `python check_groq.py`.

## API
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | none | IP rate-limited; returns access + refresh tokens |
| POST | `/api/auth/refresh` | refresh token | |
| GET | `/api/me`, `/api/me/appointments` | access token | |
| POST | `/api/chat/stream` | access token | body `{message, session_id?}`; SSE response |
| GET | `/api/admin/appointments` | admin role | |
| WS | `/ws/call` | first message `{"token": "<access jwt>"}` | voice; token never appears in a URL |

SSE events: `start {session_id}`, `token {text}`, `tool {name,status}`, `done {reply,latency_ms,model}`, `error {message}`.
Errors before streaming use HTTP codes: 401 (auth), 422 (guardrail block, with `detail.code`), 429 (rate limit, with `Retry-After`).

```bash
curl -N -X POST localhost:8000/api/chat/stream -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" -d '{"message":"Do you have a pediatrics slot tomorrow?"}'
```

## Test
Tests need a throwaway Postgres database whose name contains `test` (the suite truncates tables):
```bash
docker compose exec db psql -U clinic -d postgres -c "CREATE DATABASE clinic_test"
export TEST_DATABASE_URL=postgresql://clinic:clinic_dev_pw@localhost:5432/clinic_test   # PowerShell: $env:TEST_DATABASE_URL="..."
pytest -q
```
The LLM is replaced by a scripted fake model, so tests run offline but still exercise the real LangChain agent loop,
tool execution, SSE streaming, and Postgres.

## Design notes
- **Identity comes from the JWT, never from the model.** Tools are created per request and bound to the user id; the LLM can't pass a user id or phone number, so it can't touch another patient's appointments.
- **No double-booking:** partial unique index on `(doctor_id, slot_start) WHERE status='booked'` plus `INSERT ... ON CONFLICT DO NOTHING`; a test fires 20 concurrent bookings at one slot and asserts exactly one wins.
- **Confirm before booking:** `book_appointment` refuses unless `confirmed=true`, and the prompt requires a spoken or typed "yes".
- **Guardrails run before the LLM**; blocked or emergency messages never reach the model. They are heuristics, so the hard safety boundary is the tool layer above.
- **Cancellation semantics:** history is committed only when a turn completes, so a client disconnect or voice barge-in leaves no half-finished messages.
- **Model fallback:** primary model, then fallback, as long as no tokens have been streamed yet.

## Known limits (be honest about these in interviews)
- Rate limiter and chat memory are in-memory: fine for one process, use Redis for several workers.
- Tokens are kept in `sessionStorage` (readable by any XSS). Safer: httpOnly cookie for the refresh token plus CSRF protection.
- Refresh tokens are stateless and not rotated or revocable; emails are not verified; no password reset.
- Set a strong `JWT_SECRET` in production; without it a random secret is generated and logins reset on restart.
- Run behind HTTPS in production (a reverse proxy such as Caddy or nginx) and remove the published Postgres port.
- Schema is applied idempotently at startup; add Alembic migrations once the schema starts changing.
- The browser loads Silero VAD / ONNX runtime from jsDelivr (pinned versions).
