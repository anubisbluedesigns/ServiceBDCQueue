import psycopg2
import psycopg2.extras
from contextlib import contextmanager
from typing import Generator
import os

_DATABASE_URL = os.environ.get("DATABASE_URL", "")


def _new_connection():
    conn = psycopg2.connect(_DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    conn.autocommit = False
    return conn


@contextmanager
def get_cursor() -> Generator:
    conn = _new_connection()
    try:
        cur = conn.cursor()
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
