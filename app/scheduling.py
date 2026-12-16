"""Scheduling rules. The LLM never touches the DB; agent tools call these functions."""
from datetime import date, datetime, time, timedelta

from . import db

OPEN_H, CLOSE_H = 9, 17
LUNCH = (13, 14)
SLOT_MINUTES = 30
DAYS_AHEAD = 14


def label(dt: datetime) -> str:
    h12 = dt.hour % 12 or 12
    return f"{dt:%A, %B} {dt.day} at {h12}:{dt:%M} {'AM' if dt.hour < 12 else 'PM'}"


def _valid_slot(dt: datetime, now: datetime) -> bool:
    if dt <= now or dt.weekday() >= 5 or dt.minute % SLOT_MINUTES or dt.second or dt.microsecond:
        return False
    return OPEN_H <= dt.hour < CLOSE_H and not (LUNCH[0] <= dt.hour < LUNCH[1])


def available_slots(specialty: str | None = None, day: date | None = None,
                    limit: int = 6, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    with db.conn() as c:
        if specialty:
            like = f"%{specialty.lower()}%"
            doctors = c.execute("SELECT * FROM doctors WHERE lower(specialty) LIKE %s OR lower(name) LIKE %s "
                                "ORDER BY id", (like, like)).fetchall()
        else:
            doctors = c.execute("SELECT * FROM doctors ORDER BY id").fetchall()
        booked = {(r["doctor_id"], r["slot_start"]) for r in c.execute(
            "SELECT doctor_id, slot_start FROM appointments WHERE status='booked' AND slot_start > %s", (now,))}

    days = [day] if day else [now.date() + timedelta(days=i) for i in range(DAYS_AHEAD)]
    out: list[dict] = []
    for d in days:
        t = datetime.combine(d, time(OPEN_H))
        while t.hour < CLOSE_H:
            if _valid_slot(t, now):
                for doc in doctors:
                    if (doc["id"], t) not in booked:
                        out.append({"slot_id": f"{doc['id']}@{t.isoformat(timespec='minutes')}",
                                    "doctor": doc["name"], "specialty": doc["specialty"], "when": label(t)})
                        if len(out) >= limit:
                            return out
            t += timedelta(minutes=SLOT_MINUTES)
    return out


def book(slot_id: str, user_id: int, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    try:
        doc_id, iso = slot_id.split("@", 1)
        doc_id, start = int(doc_id), datetime.fromisoformat(iso)
    except ValueError:
        return {"ok": False, "error": "invalid_slot_id"}
    if not _valid_slot(start, now):
        return {"ok": False, "error": "slot_not_bookable"}
    with db.conn() as c:
        doc = c.execute("SELECT * FROM doctors WHERE id=%s", (doc_id,)).fetchone()
        if not doc:
            return {"ok": False, "error": "unknown_doctor"}
        row = c.execute(
            "INSERT INTO appointments (doctor_id, user_id, slot_start) VALUES (%s, %s, %s) "
            "ON CONFLICT (doctor_id, slot_start) WHERE status = 'booked' DO NOTHING RETURNING id",
            (doc_id, user_id, start)).fetchone()
    if not row:
        return {"ok": False, "error": "slot_taken"}
    return {"ok": True, "appointment_id": row["id"], "doctor": doc["name"], "when": label(start)}


def appointments_for(user_id: int, now: datetime | None = None) -> list[dict]:
    with db.conn() as c:
        rows = c.execute(
            "SELECT a.id, a.slot_start, d.name AS doctor FROM appointments a "
            "JOIN doctors d ON d.id = a.doctor_id "
            "WHERE a.user_id=%s AND a.status='booked' AND a.slot_start > %s ORDER BY a.slot_start",
            (user_id, now or datetime.now())).fetchall()
    return [{"appointment_id": r["id"], "doctor": r["doctor"], "when": label(r["slot_start"])} for r in rows]


def cancel(appointment_id: int, user_id: int) -> dict:
    with db.conn() as c:
        row = c.execute("UPDATE appointments SET status='cancelled' "
                        "WHERE id=%s AND user_id=%s AND status='booked' RETURNING id",
                        (appointment_id, user_id)).fetchone()
    return {"ok": True} if row else {"ok": False, "error": "not_found_or_not_yours"}


def list_all(limit: int = 100) -> list[dict]:
    with db.conn() as c:
        rows = c.execute(
            "SELECT a.id, a.slot_start, a.status, d.name AS doctor, u.full_name AS patient, u.email "
            "FROM appointments a JOIN doctors d ON d.id=a.doctor_id JOIN users u ON u.id=a.user_id "
            "ORDER BY a.slot_start DESC LIMIT %s", (limit,)).fetchall()
    return [{"id": r["id"], "doctor": r["doctor"], "patient": r["patient"], "email": r["email"],
             "status": r["status"], "when": label(r["slot_start"])} for r in rows]
