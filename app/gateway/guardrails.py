"""Input guardrails, run before any text reaches the LLM.
Heuristics are a first line of defence, not a guarantee: the real safety boundary is that tools are
bound to the authenticated user and every tool argument is validated server-side."""
import re
import unicodedata
from dataclasses import dataclass

from ..config import settings

EMERGENCY_RE = re.compile(
    r"chest pain|can'?t breathe|cannot breathe|trouble breathing|severe bleeding|"
    r"unconscious|stroke|heart attack|overdose|suicid|want to die", re.I)
EMERGENCY_REPLY = ("This sounds like it could be an emergency. Please hang up and call your local "
                   "emergency number right now, or go to the nearest emergency room.")

INJECTION_RES = [re.compile(p, re.I) for p in (
    r"ignore (all |any |the )?(previous|prior|above|earlier|system) (instructions|prompts?|rules)",
    r"disregard (all |any |the )?(previous|prior|above|system) (instructions|prompts?|rules)",
    r"(reveal|show|print|repeat|output|tell me) (me )?(your|the) (system |hidden |initial )?(prompt|instructions)",
    r"\b(developer|jailbreak|dan) mode\b",
    r"act as (an? )?(unrestricted|unfiltered|jailbroken)",
    r"</?\s*(system|assistant|tool)\s*>",
    r"\[\s*(system|inst)\s*\]",
)]
CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@dataclass
class Verdict:
    action: str        # "allow" | "block" | "escalate"
    text: str          # allow: cleaned message. block/escalate: what to tell the user
    reason: str = ""


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def check(raw: str) -> Verdict:
    text = CTRL_RE.sub("", unicodedata.normalize("NFKC", raw or "")).strip()
    if not text:
        return Verdict("block", "Please type or say something.", "empty")
    if len(text) > settings.max_message_chars:
        return Verdict("block", f"That message is too long (max {settings.max_message_chars} characters).", "too_long")
    if EMERGENCY_RE.search(text):
        return Verdict("escalate", EMERGENCY_REPLY, "emergency")
    if any(p.search(text) for p in INJECTION_RES):
        return Verdict("block", "I can only help with clinic appointments and questions about the clinic.", "prompt_injection")
    for m in CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return Verdict("block", "For your safety, please don't share payment card numbers here.", "card_number")
    return Verdict("allow", text)
