"""Pure scheduling logic. The LLM never touches the DB; it calls tools that call this."""
import re
import sqlite3
from datetime import date, datetime, time, timedelta

from . import db

OPEN_H, CLOSE_H = 9, 17          # clinic hours
LUNCH = (13, 14)                 # closed 13:00-14:00
SLOT_MINUTES = 30
DAYS_AHEAD = 14


def label(dt: datetime) -> str:
    h12 = dt.hour % 12 or 12
    return f"{dt:%A, %B} {dt.day} at {h12}:{dt:%M} {'AM' if dt.hour < 12 else 'PM'}"


def _digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def _valid_slot(dt: datetime, now: datetime) -> bool:
    if dt <= now or dt.weekday() >= 5:
        return False
    if dt.minute % SLOT_MINUTES or dt.second:
        return False
    if not (OPEN_H <= dt.hour < CLOSE_H) or LUNCH[0] <= dt.hour < LUNCH[1]:
        return False
    return True


def available_slots(specialty: str | None = None, day: date | None = None,
                    limit: int = 6, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    with db.conn() as c:
        if specialty:
            like = f"%{specialty.lower()}%"
            doctors = c.execute(
                "SELECT * FROM doctors WHERE lower(specialty) LIKE ? OR lower(name) LIKE ?",
                (like, like)).fetchall()
        else:
            doctors = c.execute("SELECT * FROM doctors").fetchall()
        booked = {(r["doctor_id"], r["slot_start"]) for r in c.execute(
            "SELECT doctor_id, slot_start FROM appointments WHERE status='booked'")}

    days = [day] if day else [now.date() + timedelta(days=i) for i in range(DAYS_AHEAD)]
    out: list[dict] = []
    for d in days:
        t = datetime.combine(d, time(OPEN_H))
        while t.hour < CLOSE_H:
            if _valid_slot(t, now):
                for doc in doctors:
                    iso = t.isoformat(timespec="minutes")
                    if (doc["id"], iso) not in booked:
                        out.append({"slot_id": f"{doc['id']}@{iso}", "doctor": doc["name"],
                                    "specialty": doc["specialty"], "when": label(t)})
                        if len(out) >= limit:
                            return out
            t += timedelta(minutes=SLOT_MINUTES)
    return out


def book(slot_id: str, patient_name: str, phone: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    try:
        doc_id, iso = slot_id.split("@", 1)
        doc_id, start = int(doc_id), datetime.fromisoformat(iso)
    except ValueError:
        return {"ok": False, "error": "invalid_slot_id"}
    if not patient_name.strip() or len(_digits(phone)) < 7:
        return {"ok": False, "error": "need_valid_name_and_phone"}
    if not _valid_slot(start, now):
        return {"ok": False, "error": "slot_not_bookable"}
    with db.conn() as c:
        doc = c.execute("SELECT * FROM doctors WHERE id=?", (doc_id,)).fetchone()
        if not doc:
            return {"ok": False, "error": "unknown_doctor"}
        try:
            cur = c.execute(
                "INSERT INTO appointments (doctor_id, slot_start, patient_name, phone) VALUES (?,?,?,?)",
                (doc_id, start.isoformat(timespec="minutes"), patient_name.strip(), _digits(phone)))
        except sqlite3.IntegrityError:
            return {"ok": False, "error": "slot_taken"}
    return {"ok": True, "appointment_id": cur.lastrowid, "doctor": doc["name"], "when": label(start)}


def appointments_for(phone: str) -> list[dict]:
    with db.conn() as c:
        rows = c.execute(
            """SELECT a.id, a.slot_start, d.name AS doctor FROM appointments a
               JOIN doctors d ON d.id = a.doctor_id
               WHERE a.phone=? AND a.status='booked' AND a.slot_start > ? ORDER BY a.slot_start""",
            (_digits(phone), datetime.now().isoformat(timespec="minutes"))).fetchall()
    return [{"appointment_id": r["id"], "doctor": r["doctor"],
             "when": label(datetime.fromisoformat(r["slot_start"]))} for r in rows]


def cancel(appointment_id: int, phone: str) -> dict:
    with db.conn() as c:
        cur = c.execute(
            "UPDATE appointments SET status='cancelled' WHERE id=? AND phone=? AND status='booked'",
            (appointment_id, _digits(phone)))
    return {"ok": True} if cur.rowcount else {"ok": False, "error": "not_found_or_phone_mismatch"}
