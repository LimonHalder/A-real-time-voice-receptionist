"""Tool schemas the LLM sees + validated handlers. Business rules live in scheduling.py."""
import json
from datetime import date

from . import scheduling

TOOLS = [
    {"type": "function", "function": {
        "name": "check_availability",
        "description": "List open appointment slots. Optionally filter by specialty/doctor name and by date.",
        "parameters": {"type": "object", "properties": {
            "specialty": {"type": "string", "description": "e.g. pediatrics, dermatology, general practice, or a doctor's name"},
            "date": {"type": "string", "description": "YYYY-MM-DD"}}}}},
    {"type": "function", "function": {
        "name": "book_appointment",
        "description": "Book a slot. Only call after the patient has verbally confirmed the exact details; set confirmed=true.",
        "parameters": {"type": "object", "properties": {
            "slot_id": {"type": "string", "description": "slot_id exactly as returned by check_availability"},
            "patient_name": {"type": "string"},
            "phone": {"type": "string"},
            "confirmed": {"type": "boolean"}},
            "required": ["slot_id", "patient_name", "phone", "confirmed"]}}},
    {"type": "function", "function": {
        "name": "find_appointments",
        "description": "List a patient's upcoming appointments by phone number.",
        "parameters": {"type": "object", "properties": {"phone": {"type": "string"}}, "required": ["phone"]}}},
    {"type": "function", "function": {
        "name": "cancel_appointment",
        "description": "Cancel an appointment. Needs the appointment_id and the phone it was booked with. Confirm with the patient first.",
        "parameters": {"type": "object", "properties": {
            "appointment_id": {"type": "integer"}, "phone": {"type": "string"}},
            "required": ["appointment_id", "phone"]}}},
]


def run(name: str, raw_args: str) -> str:
    """Execute a tool call; always returns a JSON string (errors included) for the LLM."""
    try:
        a = json.loads(raw_args or "{}")
        if name == "check_availability":
            day = date.fromisoformat(a["date"]) if a.get("date") else None
            slots = scheduling.available_slots(a.get("specialty"), day)
            return json.dumps({"slots": slots} if slots else {"slots": [], "note": "no availability for that request"})
        if name == "book_appointment":
            if a.get("confirmed") is not True:
                return json.dumps({"ok": False, "error": "patient_has_not_confirmed; read details back and ask yes/no"})
            return json.dumps(scheduling.book(a["slot_id"], a["patient_name"], a["phone"]))
        if name == "find_appointments":
            return json.dumps({"appointments": scheduling.appointments_for(a["phone"])})
        if name == "cancel_appointment":
            return json.dumps(scheduling.cancel(int(a["appointment_id"]), a["phone"]))
        return json.dumps({"error": f"unknown tool {name}"})
    except (KeyError, ValueError, TypeError) as e:
        return json.dumps({"error": f"bad arguments: {e}"})
