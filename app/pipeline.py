
"""Authenticated voice session:
audio in -> STT -> guardrails -> LangChain agent -> TTS,
with browser VAD and barge-in support.
"""

import asyncio
import contextlib
import json
import logging
import time
import uuid

from fastapi import WebSocket, WebSocketDisconnect

from . import providers
from .agent import service
from .config import settings
from .gateway import guardrails, ratelimit

log = logging.getLogger("pipeline")


class CallSession:
    def __init__(self, ws: WebSocket, user: dict):
        self.ws = ws
        self.user = user

        self.session_id = f"voice-{uuid.uuid4().hex[:12]}"

        self.tts = providers.make_tts()

        self.task: asyncio.Task | None = None

        # Prevent overlapping WebSocket writes.
        self.ws_lock = asyncio.Lock()

        # Track whether the agent is currently speaking.
        self.is_speaking = False

        self.greeting = (
            f"Hello {user['full_name'].split()[0]}, "
            f"thank you for calling {settings.clinic_name}. "
            "How can I help you today?"
        )

    async def _send_json(self, data: dict) -> None:
        async with self.ws_lock:
            await self.ws.send_json(data)

    async def _send_audio(self, audio: bytes) -> None:
        async with self.ws_lock:
            await self.ws.send_bytes(audio)

    async def run(self) -> None:
        try:
            # Initial greeting.
            await self._say(self.greeting)

            while True:
                msg = await self.ws.receive()

                if msg["type"] == "websocket.disconnect":
                    log.info("WebSocket disconnected: %s", self.session_id)
                    break

                if msg.get("text"):
                    try:
                        data = json.loads(msg["text"])
                    except json.JSONDecodeError:
                        log.warning("Invalid WebSocket JSON received")
                        continue

                    if data.get("type") == "interrupt":
                        log.info("Barge-in received")
                        await self._cancel()
                        continue

                if msg.get("bytes"):
                    # A new user utterance supersedes the previous turn.
                    await self._cancel()

                    self.task = asyncio.create_task(
                        self._turn(msg["bytes"])
                    )

        except WebSocketDisconnect:
            log.info("WebSocket disconnected")

        except Exception:
            log.exception("Voice session failed")

        finally:
            await self._cancel()

            with contextlib.suppress(Exception):
                await self.ws.close()

    async def _cancel(self) -> None:
        task = self.task

        if task and not task.done():
            log.info("Cancelling active voice task")

            task.cancel()

            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

        self.task = None

    async def _say(self, text: str) -> None:
        if not text or not text.strip():
            log.warning("Empty TTS input")
            return

        mode = (
            "browser"
            if isinstance(self.tts, providers.BrowserTTS)
            else "piper"
        )

        log.info("TTS INPUT (%s chars): %s", len(text), text)

        start = time.perf_counter()

        await self._send_json({
            "type": "reply",
            "text": text,
            "tts": mode,
        })

        self.is_speaking = True

        try:
            # Generate the complete audio.
            audio = await self.tts.synth(text)

            synthesis_time = time.perf_counter() - start

            if not audio:
                log.error("TTS returned empty audio")
                return

            log.info(
                "TTS GENERATED: %s bytes in %.2f seconds",
                len(audio),
                synthesis_time,
            )

            # Send the complete audio buffer.
            await self._send_audio(audio)

            log.info(
                "AUDIO SENT: %s bytes",
                len(audio),
            )

            await self._send_json({
                "type": "audio_complete",
                "bytes": len(audio),
            })

        except asyncio.CancelledError:
            log.info("TTS cancelled by interruption")
            raise

        except Exception:
            log.exception("TTS synthesis/playback delivery failed")
            raise

        finally:
            self.is_speaking = False

    async def _turn(self, wav: bytes) -> None:
        t0 = time.perf_counter()

        try:
            # Rate limiting.
            ok, _ = ratelimit.limiters["chat"].check(
                f"user:{self.user['id']}"
            )

            if not ok:
                await self._say(
                    "You're talking faster than I can keep up. "
                    "Please wait a moment and try again."
                )
                return

            # Speech-to-text.
            text = await providers.transcribe(wav)

            t1 = time.perf_counter()

            log.info("STT RESULT: %s", text)

            if not text or len(text.strip()) < 2:
                await self._send_json({
                    "type": "status",
                    "state": "idle",
                })
                return

            await self._send_json({
                "type": "user",
                "text": text,
            })

            # Guardrails.
            verdict = guardrails.check(text)

            if verdict.action == "allow":
                reply = await service.reply(
                    self.user,
                    self.session_id,
                    verdict.text,
                )
            else:
                reply = verdict.text

            t2 = time.perf_counter()

            log.info(
                "AGENT RESPONSE (%s chars): %s",
                len(reply),
                reply,
            )

            # Text-to-speech.
            await self._say(reply)

            t3 = time.perf_counter()

            metrics = {
                "stt_ms": int((t1 - t0) * 1000),
                "llm_ms": int((t2 - t1) * 1000),
                "tts_ms": int((t3 - t2) * 1000),
                "total_ms": int((t3 - t0) * 1000),
            }

            log.info("TURN METRICS: %s", metrics)

            await self._send_json({
                "type": "metrics",
                **metrics,
            })

            await self._send_json({
                "type": "status",
                "state": "idle",
            })

        except asyncio.CancelledError:
            log.info("Turn cancelled by barge-in")
            raise

        except Exception:
            log.exception("Turn failed")

            with contextlib.suppress(Exception):
                await self._say(
                    "Sorry, something went wrong on my side. "
                    "Could you say that again?"
                )
