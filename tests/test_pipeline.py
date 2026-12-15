"""End-to-end test of the WebSocket + agent + tools with the network providers faked."""
import json

import pytest
from fastapi.testclient import TestClient

from app import db, providers
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))

    async def fake_stt(_wav):
        return "Hi, I need a pediatrics appointment"

    calls = {"n": 0}

    async def fake_chat(messages, tools):
        calls["n"] += 1
        if calls["n"] == 1:   # first LLM round: ask for availability via a tool call
            return {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function",
                 "function": {"name": "check_availability", "arguments": json.dumps({"specialty": "pediatrics"})}}]}
        assert messages[-1]["role"] == "tool" and "slots" in messages[-1]["content"]
        return {"role": "assistant", "content": "Dr. Chen has an opening. Shall I book it?"}

    monkeypatch.setattr(providers, "transcribe", fake_stt)
    monkeypatch.setattr(providers, "chat", fake_chat)
    with TestClient(app) as c:
        yield c


def test_full_turn_with_tool_call(client):
    with client.websocket_connect("/ws/call") as ws:
        assert ws.receive_json()["type"] == "reply"            # greeting
        ws.send_bytes(b"fake-wav")
        assert ws.receive_json() == {"type": "user", "text": "Hi, I need a pediatrics appointment"}
        reply = ws.receive_json()
        assert reply["type"] == "reply" and "Dr. Chen" in reply["text"]
        assert ws.receive_json()["type"] == "metrics"


def test_emergency_skips_llm(client, monkeypatch):
    async def stt(_): return "I have chest pain"
    async def boom(*a): raise AssertionError("LLM must not be called")
    monkeypatch.setattr(providers, "transcribe", stt)
    monkeypatch.setattr(providers, "chat", boom)
    with client.websocket_connect("/ws/call") as ws:
        ws.receive_json()
        ws.send_bytes(b"x"); ws.receive_json()
        assert "emergency" in ws.receive_json()["text"].lower()
