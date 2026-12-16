"""LangChain agent + streaming + per-session memory.

stream_reply() yields dict events: token | tool | done | error.
History is committed only after a turn completes, so a cancelled turn (client disconnect or
voice barge-in) leaves no half-finished messages behind."""
import logging
import time
from collections import OrderedDict

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_groq import ChatGroq

from ..config import settings
from .prompt import build_prompt
from .tools import make_tools

log = logging.getLogger("agent")
MAX_HISTORY, SESSION_TTL, MAX_SESSIONS = 40, 3600, 2000
FALLBACK_TEXT = "I'm sorry, I'm having trouble right now. Could you try again in a moment?"


def make_model(name: str) -> ChatGroq:
    return ChatGroq(model=name, temperature=0.3, max_tokens=1024, reasoning_effort="low",
                    timeout=30, max_retries=1, api_key=settings.groq_api_key or None)


# ---------- session memory (in-memory; use Redis/Postgres for multiple workers) ----------
_sessions: "OrderedDict[tuple[int, str], tuple[float, list[BaseMessage]]]" = OrderedDict()


def _get(key) -> list[BaseMessage]:
    entry = _sessions.get(key)
    if entry and time.monotonic() - entry[0] < SESSION_TTL:
        return list(entry[1])
    _sessions.pop(key, None)
    return []


def _put(key, messages: list[BaseMessage]) -> None:
    if len(messages) > MAX_HISTORY:      # cut at a human turn so tool-call/result pairs stay intact
        start = next((i for i in range(len(messages) - MAX_HISTORY, len(messages))
                      if isinstance(messages[i], HumanMessage)), len(messages) - 1)
        messages = messages[start:]
    _sessions[key] = (time.monotonic(), messages)
    _sessions.move_to_end(key)
    while len(_sessions) > MAX_SESSIONS:
        _sessions.popitem(last=False)


def clear_sessions() -> None:
    _sessions.clear()


def _text(msg: BaseMessage) -> str:
    c = msg.content
    if isinstance(c, str):
        return c
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in c)


# ---------- streaming ----------
async def stream_reply(user: dict, session_id: str, text: str):
    key = (user["id"], session_id)
    history = _get(key)
    last_err = ""
    for model_name in (settings.llm_model, settings.llm_fallback_model):
        emitted = False
        try:
            agent = create_agent(make_model(model_name), make_tools(user), system_prompt=build_prompt(user))
            final: list[BaseMessage] | None = None
            async for ev in agent.astream_events({"messages": history + [HumanMessage(text)]},
                                                 version="v2", config={"recursion_limit": 12}):
                kind = ev["event"]
                if kind == "on_chat_model_stream":
                    chunk = ev["data"]["chunk"]
                    if isinstance(chunk.content, str) and chunk.content and not chunk.tool_call_chunks:
                        emitted = True
                        yield {"type": "token", "text": chunk.content}
                elif kind in ("on_tool_start", "on_tool_end"):
                    yield {"type": "tool", "name": ev["name"], "status": "start" if kind == "on_tool_start" else "end"}
                elif kind == "on_chain_end" and not ev.get("parent_ids"):
                    out = ev["data"].get("output")
                    if isinstance(out, dict) and "messages" in out:
                        final = out["messages"]
            if final is None:
                raise RuntimeError("agent produced no final state")
            _put(key, final)
            reply = next((_text(m) for m in reversed(final) if isinstance(m, AIMessage) and _text(m).strip()), FALLBACK_TEXT)
            yield {"type": "done", "reply": reply.strip(), "model": model_name}
            return
        except Exception as e:     # CancelledError is BaseException, so barge-in/disconnect passes through
            last_err = f"{model_name}: {type(e).__name__}: {e}"
            log.error("agent failed (%s)", last_err)
            if emitted:            # can't switch models after the user already saw tokens
                break
    yield {"type": "error", "message": "The assistant is unavailable right now. Please try again."}


async def reply(user: dict, session_id: str, text: str) -> str:
    """Non-streaming helper (voice): returns the final reply text."""
    async for ev in stream_reply(user, session_id, text):
        if ev["type"] == "done":
            return ev["reply"]
        if ev["type"] == "error":
            break
    return FALLBACK_TEXT
