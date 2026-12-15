"""Per-call session: audio in -> STT -> agent -> TTS -> out, with barge-in cancellation.
VAD runs in the browser (Silero), so the server only receives finished utterances
and an explicit 'interrupt' message when the caller starts talking over the agent."""
import asyncio
import contextlib
import json
import logging
import time

from fastapi import WebSocket

from . import providers
from .agent import Agent

log = logging.getLogger("pipeline")


class CallSession:
    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.agent = Agent()
        self.tts = providers.make_tts()
        self.task: asyncio.Task | None = None

    async def run(self) -> None:
        try:
            await self._say(self.agent.greeting)
            while True:
                msg = await self.ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes"):
                    await self._cancel()
                    self.task = asyncio.create_task(self._turn(msg["bytes"]))
                elif msg.get("text") and json.loads(msg["text"]).get("type") == "interrupt":
                    await self._cancel()
        finally:
            await self._cancel()

    async def _cancel(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.task
        self.task = None

    async def _say(self, text: str) -> None:
        await self.ws.send_json({"type": "reply", "text": text, "tts": "piper" if not isinstance(
            self.tts, providers.BrowserTTS) else "browser"})
        audio = await self.tts.synth(text)
        if audio:
            await self.ws.send_bytes(audio)

    async def _turn(self, wav: bytes) -> None:
        t0 = time.perf_counter()
        try:
            text = await providers.transcribe(wav)
            t1 = time.perf_counter()
            if len(text) < 2:
                await self.ws.send_json({"type": "status", "state": "idle"})
                return
            await self.ws.send_json({"type": "user", "text": text})
            reply = await self.agent.respond(text)
            t2 = time.perf_counter()
            await self._say(reply)
            t3 = time.perf_counter()
            m = {"stt_ms": int((t1 - t0) * 1000), "llm_ms": int((t2 - t1) * 1000),
                 "tts_ms": int((t3 - t2) * 1000), "total_ms": int((t3 - t0) * 1000)}
            log.info("turn %s", m)
            await self.ws.send_json({"type": "metrics", **m})
        except asyncio.CancelledError:
            log.info("turn cancelled by barge-in")
            raise
        except Exception:
            log.exception("turn failed")
            await self._say("Sorry, something went wrong on my side. Could you say that again?")
