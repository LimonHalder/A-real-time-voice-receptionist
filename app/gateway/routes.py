"""Public HTTP API: auth, profile, SSE chat, admin."""
import asyncio
import json
import logging
import re
import time
import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import scheduling, users
from ..agent import service
from . import auth, guardrails
from .ratelimit import limit_ip, limit_user

log = logging.getLogger("routes")
router = APIRouter(prefix="/api", dependencies=[Depends(limit_ip("api"))])


class RegisterIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=7, max_length=20)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class RefreshIn(BaseModel):
    refresh_token: str


class ChatIn(BaseModel):
    message: str = Field(max_length=5000)   # hard cap; guardrails enforce the tighter product limit
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")


# ---------- auth ----------
@router.post("/auth/register", status_code=201, dependencies=[Depends(limit_ip("auth"))])
async def register(body: RegisterIn):
    if len(re.sub(r"\D", "", body.phone)) < 7:
        raise HTTPException(422, "Phone number looks invalid")
    pw_hash = await asyncio.to_thread(auth.hash_password, body.password)
    user = await asyncio.to_thread(users.create, body.email, pw_hash, body.full_name, body.phone)
    if not user:
        raise HTTPException(409, "An account with this email already exists")
    return auth.issue_tokens(user)


@router.post("/auth/login", dependencies=[Depends(limit_ip("auth"))])
async def login(body: LoginIn):
    user = await asyncio.to_thread(auth.check_login, body.email, body.password)
    if not user:
        raise HTTPException(401, "Invalid email or password")
    return auth.issue_tokens(user)


@router.post("/auth/refresh", dependencies=[Depends(limit_ip("auth"))])
async def refresh(body: RefreshIn):
    try:
        user = await asyncio.to_thread(auth.user_from_token, body.refresh_token, "refresh")
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Invalid or expired refresh token")
    return auth.issue_tokens(user)


# ---------- profile ----------
@router.get("/me")
async def me(user: dict = Depends(auth.current_user)):
    return user


@router.get("/me/appointments")
async def my_appointments(user: dict = Depends(auth.current_user)):
    return await asyncio.to_thread(scheduling.appointments_for, user["id"])


# ---------- chat (Server-Sent Events) ----------
def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
async def chat_stream(body: ChatIn, user: dict = Depends(limit_user("chat"))):
    verdict = guardrails.check(body.message)
    if verdict.action == "block":
        log.info("guardrail blocked user=%s reason=%s", user["id"], verdict.reason)
        raise HTTPException(422, detail={"code": verdict.reason, "message": verdict.text})
    session_id = body.session_id or uuid.uuid4().hex

    async def events():
        yield sse("start", {"session_id": session_id})
        if verdict.action == "escalate":     # no LLM involved
            yield sse("token", {"text": verdict.text})
            yield sse("done", {"reply": verdict.text, "escalated": True})
            return
        t0 = time.perf_counter()
        try:
            async for ev in service.stream_reply(user, session_id, verdict.text):
                kind = ev.pop("type")
                if kind == "done":
                    ev["latency_ms"] = int((time.perf_counter() - t0) * 1000)
                yield sse(kind, ev)
        except asyncio.CancelledError:       # client disconnected; history is not committed
            raise
        except Exception:
            log.exception("chat stream failed")
            yield sse("error", {"message": "The assistant is unavailable right now. Please try again."})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- admin ----------
@router.get("/admin/appointments")
async def admin_appointments(_: dict = Depends(auth.require_admin)):
    return await asyncio.to_thread(scheduling.list_all)
