"""LangChain tools, created per request and bound to the authenticated user.
The model can never pass a user id or phone number: identity comes from the JWT."""
import asyncio
import json
from datetime import date

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from .. import scheduling


class AvailabilityArgs(BaseModel):
    specialty: str | None = Field(None, description="e.g. pediatrics, dermatology, general practice, or a doctor's name")
    date: str | None = Field(None, description="YYYY-MM-DD")


class BookArgs(BaseModel):
    slot_id: str = Field(description="slot_id exactly as returned by check_availability")
    confirmed: bool = Field(description="true only after the caller verbally confirmed the details")


class CancelArgs(BaseModel):
    appointment_id: int


class NoArgs(BaseModel):
    pass


def make_tools(user: dict) -> list[StructuredTool]:
    uid = user["id"]

    async def check_availability(specialty: str | None = None, date: str | None = None) -> str:
        try:
            day = date_cls.fromisoformat(date) if date else None
        except ValueError:
            return json.dumps({"error": "date must be YYYY-MM-DD"})
        slots = await asyncio.to_thread(scheduling.available_slots, specialty, day)
        return json.dumps({"slots": slots} if slots else {"slots": [], "note": "no availability for that request"})

    async def book_appointment(slot_id: str, confirmed: bool) -> str:
        if confirmed is not True:
            return json.dumps({"ok": False, "error": "caller has not confirmed; read details back and ask yes or no"})
        return json.dumps(await asyncio.to_thread(scheduling.book, slot_id, uid))

    async def find_my_appointments() -> str:
        return json.dumps({"appointments": await asyncio.to_thread(scheduling.appointments_for, uid)})

    async def cancel_appointment(appointment_id: int) -> str:
        return json.dumps(await asyncio.to_thread(scheduling.cancel, appointment_id, uid))

    date_cls = date
    return [
        StructuredTool.from_function(coroutine=check_availability, name="check_availability", args_schema=AvailabilityArgs,
                                     description="List open appointment slots, optionally filtered by specialty/doctor and date."),
        StructuredTool.from_function(coroutine=book_appointment, name="book_appointment", args_schema=BookArgs,
                                     description="Book a slot for the caller. Only after they verbally confirmed; set confirmed=true."),
        StructuredTool.from_function(coroutine=find_my_appointments, name="find_my_appointments", args_schema=NoArgs,
                                     description="List the caller's upcoming appointments."),
        StructuredTool.from_function(coroutine=cancel_appointment, name="cancel_appointment", args_schema=CancelArgs,
                                     description="Cancel one of the caller's appointments by id. Confirm with the caller first."),
    ]
