import psycopg

from . import db

PUBLIC = "id, email, full_name, phone, role"


def create(email: str, password_hash: str, full_name: str, phone: str, role: str = "patient") -> dict | None:
    """Returns the public user row, or None if the email already exists."""
    try:
        with db.conn() as c:
            return c.execute(
                f"INSERT INTO users (email, password_hash, full_name, phone, role) "
                f"VALUES (%s, %s, %s, %s, %s) RETURNING {PUBLIC}",
                (email.strip().lower(), password_hash, full_name.strip(), phone.strip(), role)).fetchone()
    except psycopg.errors.UniqueViolation:
        return None


def by_email(email: str) -> dict | None:
    """Includes password_hash; never return this row to clients."""
    with db.conn() as c:
        return c.execute("SELECT * FROM users WHERE email = %s", (email.strip().lower(),)).fetchone()


def by_id(user_id: int) -> dict | None:
    with db.conn() as c:
        return c.execute(f"SELECT {PUBLIC} FROM users WHERE id = %s", (user_id,)).fetchone()
