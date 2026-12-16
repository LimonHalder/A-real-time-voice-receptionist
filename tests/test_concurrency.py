"""20 simultaneous callers fight for one slot: exactly one wins, zero double-bookings."""
from concurrent.futures import ThreadPoolExecutor

from app import db, scheduling as s


def test_only_one_booking_wins_under_contention(make_user):
    ids = [make_user(i)["id"] for i in range(1, 21)]
    slot = s.available_slots(limit=1)[0]["slot_id"]
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda uid: s.book(slot, uid), ids))
    assert sum(r["ok"] for r in results) == 1
    assert all(r["error"] == "slot_taken" for r in results if not r["ok"])
    with db.conn() as c:
        assert c.execute("SELECT count(*) AS n FROM appointments WHERE status='booked'").fetchone()["n"] == 1
