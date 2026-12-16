import os

import pytest

from app import db, users
from app.agent import service
from app.gateway import ratelimit

TEST_URL = os.getenv("TEST_DATABASE_URL")


@pytest.fixture(scope="session", autouse=True)
def _database():
    if not TEST_URL:
        pytest.skip("set TEST_DATABASE_URL to a throwaway Postgres database to run these tests")
    assert "test" in TEST_URL, "refusing to TRUNCATE a database whose URL doesn't contain 'test'"
    db.DATABASE_URL = TEST_URL
    db.init_pool()
    db.init_schema()
    yield
    db.close_pool()


@pytest.fixture(autouse=True)
def _clean(_database):
    with db.conn() as c:
        c.execute("TRUNCATE appointments, users RESTART IDENTITY CASCADE")
    ratelimit.reset()
    service.clear_sessions()
    yield


@pytest.fixture
def make_user():
    def _make(i: int = 1, role: str = "patient") -> dict:
        return users.create(f"user{i}@example.com", "not-a-real-hash", f"Test User{i}", f"555000{i:04d}", role)
    return _make
