from datetime import date, datetime

import pytest

from app import scheduling as s

NOW = datetime(2026, 12, 14, 8, 0)  # a Monday morning


def first_slot(**kw):
    return s.available_slots(now=NOW, limit=1, **kw)[0]


def test_slots_are_future_weekday_and_not_lunch():
    slots = s.available_slots(now=NOW, limit=300)
    assert slots
    for sl in slots:
        dt = datetime.fromisoformat(sl["slot_id"].split("@")[1])
        assert dt > NOW and dt.weekday() < 5 and dt.hour != 13


def test_double_booking_rejected(make_user):
    a, b = make_user(1), make_user(2)
    sl = first_slot()
    assert s.book(sl["slot_id"], a["id"], now=NOW)["ok"]
    assert s.book(sl["slot_id"], b["id"], now=NOW) == {"ok": False, "error": "slot_taken"}
    assert sl["slot_id"] not in [x["slot_id"] for x in s.available_slots(now=NOW, limit=300)]


def test_only_owner_can_cancel_and_slot_is_rebookable(make_user):
    a, b = make_user(1), make_user(2)
    sl = first_slot()
    appt = s.book(sl["slot_id"], a["id"], now=NOW)["appointment_id"]
    assert not s.cancel(appt, b["id"])["ok"]                       # someone else's appointment
    assert s.appointments_for(a["id"], now=NOW)[0]["appointment_id"] == appt
    assert s.cancel(appt, a["id"])["ok"]
    assert s.book(sl["slot_id"], b["id"], now=NOW)["ok"]


@pytest.mark.parametrize("iso", ["2026-12-15T13:00", "2026-12-19T10:00", "2026-12-15T09:10", "2026-12-14T07:30"])
def test_invalid_slots_rejected(make_user, iso):
    assert not s.book(f"1@{iso}", make_user()["id"], now=NOW)["ok"]


def test_unknown_doctor_and_garbage_ids(make_user):
    u = make_user()["id"]
    assert s.book("99@2026-12-15T09:00", u, now=NOW)["error"] == "unknown_doctor"
    assert s.book("nonsense", u, now=NOW)["error"] == "invalid_slot_id"


def test_specialty_filter_and_single_day():
    sl = s.available_slots("pediatrics", date(2026, 12, 15), now=NOW, limit=3)
    assert sl and all(x["specialty"] == "pediatrics" for x in sl)
