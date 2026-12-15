from datetime import date, datetime

import pytest

from app import db, scheduling as s

NOW = datetime(2026, 12, 14, 8, 0)  # a Monday morning


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    db.init_db()


def first_slot(**kw):
    return s.available_slots(now=NOW, limit=1, **kw)[0]


def test_slots_are_future_weekday_and_not_lunch():
    slots = s.available_slots(now=NOW, limit=200)
    assert slots
    for sl in slots:
        dt = datetime.fromisoformat(sl["slot_id"].split("@")[1])
        assert dt > NOW and dt.weekday() < 5 and dt.hour != 13


def test_book_then_double_book_fails():
    sl = first_slot()
    assert s.book(sl["slot_id"], "Ann Lee", "555-123-4567", now=NOW)["ok"]
    again = s.book(sl["slot_id"], "Bob", "555-999-0000", now=NOW)
    assert again == {"ok": False, "error": "slot_taken"}


def test_booked_slot_disappears_from_availability():
    sl = first_slot()
    s.book(sl["slot_id"], "Ann Lee", "5551234567", now=NOW)
    assert sl["slot_id"] not in [x["slot_id"] for x in s.available_slots(now=NOW, limit=200)]


def test_cancel_frees_slot_and_requires_matching_phone():
    sl = first_slot()
    appt = s.book(sl["slot_id"], "Ann Lee", "5551234567", now=NOW)["appointment_id"]
    assert not s.cancel(appt, "0000000")["ok"]
    assert s.cancel(appt, "555-123-4567")["ok"]
    assert s.book(sl["slot_id"], "Bob", "5559990000", now=NOW)["ok"]  # rebookable


@pytest.mark.parametrize("iso", [
    "2026-12-15T13:00",  # lunch
    "2026-12-19T10:00",  # Saturday
    "2026-12-15T09:10",  # off-grid
    "2026-12-14T07:30",  # past / before open
])
def test_invalid_slots_rejected(iso):
    assert not s.book(f"1@{iso}", "Ann Lee", "5551234567", now=NOW)["ok"]


def test_specialty_filter_and_single_day():
    sl = s.available_slots("pediatrics", date(2026, 12, 15), now=NOW, limit=3)
    assert sl and all(x["specialty"] == "pediatrics" for x in sl)


def test_requires_name_and_phone():
    sl = first_slot()
    assert s.book(sl["slot_id"], "", "5551234567", now=NOW)["error"] == "need_valid_name_and_phone"
