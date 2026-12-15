"""Conversation brain: prompt + tool-calling loop + emergency guardrail."""
import asyncio
import re
from datetime import datetime

from . import providers, tools
from .config import ROOT, settings

EMERGENCY_RE = re.compile(
    r"chest pain|can'?t breathe|cannot breathe|trouble breathing|severe bleeding|"
    r"unconscious|stroke|heart attack|overdose|suicid|want to die", re.I)
EMERGENCY_REPLY = ("This sounds like it could be an emergency. Please hang up and call your local "
                   "emergency number right now, or go to the nearest emergency room.")

PROMPT = """You are the phone receptionist for {clinic}. You are speaking out loud on a call.

Style: warm, brief, plain spoken English. One or two short sentences per turn. Ask one question at a time. No lists, markdown, or emojis. Say times naturally, like "Wednesday at 9 AM".

Rules:
- You can book, find, and cancel appointments and answer questions using the clinic info below. Nothing else.
- Never give medical advice or diagnoses. For symptoms, offer to book an appointment.
- Never invent availability. Always call check_availability, then offer at most 3 options.
- Before booking: collect full name and phone number, read back doctor, day, time, and name, and wait for a clear "yes". Only then call book_appointment with confirmed=true. Use the slot_id exactly as returned.
- Before cancelling: confirm which appointment. Use find_appointments if the patient doesn't know the id.
- If something is outside your scope or you are stuck, offer to have the front desk call back.
- If a tool returns an error, explain simply and offer an alternative.

Today is {today}.

Clinic info:
{faq}
"""

FALLBACK = "I'm sorry, I'm having trouble right now. Could you try again in a moment?"


def build_prompt() -> str:
    faq = (ROOT / "data" / "faq.md").read_text()
    return PROMPT.format(clinic=settings.clinic_name, faq=faq,
                         today=datetime.now().strftime("%A, %B %d, %Y"))


class Agent:
    greeting = f"Hello, thank you for calling {settings.clinic_name}. How can I help you today?"

    def __init__(self):
        self.history: list[dict] = [{"role": "system", "content": build_prompt()},
                                    {"role": "assistant", "content": self.greeting}]

    async def respond(self, text: str) -> str:
        start = len(self.history)
        try:
            if EMERGENCY_RE.search(text):
                self.history += [{"role": "user", "content": text},
                                 {"role": "assistant", "content": EMERGENCY_REPLY}]
                return EMERGENCY_REPLY
            self.history.append({"role": "user", "content": text})
            for _ in range(5):  # cap tool-call rounds
                msg = await providers.chat(self.history, tools.TOOLS)
                calls = msg.get("tool_calls")
                self.history.append({"role": "assistant", "content": msg.get("content") or "",
                                     **({"tool_calls": calls} if calls else {})})
                if not calls:
                    return (msg.get("content") or FALLBACK).strip()
                for c in calls:
                    result = tools.run(c["function"]["name"], c["function"]["arguments"])
                    self.history.append({"role": "tool", "tool_call_id": c["id"], "content": result})
            return FALLBACK
        except asyncio.CancelledError:   # barge-in: forget the unfinished turn
            del self.history[start:]
            raise
