"""SQLite storage. The partial unique index is what makes double-booking impossible."""
import sqlite3

from .config import settings

DB_PATH = settings.db_path  # tests override this

SCHEMA = """
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    specialty TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id INTEGER NOT NULL REFERENCES doctors(id),
    slot_start TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_slot
    ON appointments(doctor_id, slot_start) WHERE status = 'booked';
"""

SEED_DOCTORS = [
    (1, "Dr. Sarah Rahman", "general practice"),
    (2, "Dr. Daniel Chen", "pediatrics"),
    (3, "Dr. Amina Okafor", "dermatology"),
]


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def init_db() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        if c.execute("SELECT COUNT(*) FROM doctors").fetchone()[0] == 0:
            c.executemany("INSERT INTO doctors VALUES (?, ?, ?)", SEED_DOCTORS)
