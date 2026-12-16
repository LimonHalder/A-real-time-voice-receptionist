"""PostgreSQL via a psycopg connection pool. Schema is applied idempotently on startup."""
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

DATABASE_URL = settings.database_url  # tests override this
pool: ConnectionPool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    email         TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    phone         TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'patient' CHECK (role IN ('patient', 'admin')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS doctors (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,
    specialty TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id         SERIAL PRIMARY KEY,
    doctor_id  INTEGER NOT NULL REFERENCES doctors(id),
    user_id    INTEGER NOT NULL REFERENCES users(id),
    slot_start TIMESTAMP NOT NULL,
    status     TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked', 'cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_slot
    ON appointments (doctor_id, slot_start) WHERE status = 'booked';
CREATE INDEX IF NOT EXISTS ix_appt_user ON appointments (user_id, slot_start);
"""

SEED_DOCTORS = [
    (1, "Dr. Sarah Rahman", "general practice"),
    (2, "Dr. Daniel Chen", "pediatrics"),
    (3, "Dr. Amina Okafor", "dermatology"),
]


def init_pool() -> ConnectionPool:
    global pool
    if pool is None:
        pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10,
                              kwargs={"row_factory": dict_row}, open=True)
        pool.wait(timeout=15)
    return pool


def close_pool() -> None:
    global pool
    if pool is not None:
        pool.close()
        pool = None


@contextmanager
def conn():
    """Commits on success, rolls back on exception."""
    with init_pool().connection() as c:
        yield c


def init_schema() -> None:
    with conn() as c:
        c.execute("SELECT pg_advisory_xact_lock(727001)")  # safe with several workers starting at once
        c.execute(SCHEMA)
        for row in SEED_DOCTORS:
            c.execute("INSERT INTO doctors (id, name, specialty) VALUES (%s, %s, %s) "
                      "ON CONFLICT (id) DO NOTHING", row)
