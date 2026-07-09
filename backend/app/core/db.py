import snowflake.connector
from snowflake.connector.connection import SnowflakeConnection
from cryptography.hazmat.primitives.serialization import (
    load_pem_private_key,
    Encoding,
    PrivateFormat,
    NoEncryption,
)
from contextlib import contextmanager
from typing import Generator
import threading
import time
from .config import get_settings

_CONNECTION_MAX_AGE = 4 * 60 * 60  # recycle connections after 4 hours

settings = get_settings()

# Thread-local storage for connections
_local = threading.local()


def _load_private_key() -> bytes:
    """Load private key from PEM string stored in env var."""
    pem = settings.snowflake_private_key_pem
    # Render stores multiline env vars — normalize line endings
    pem = pem.replace("\\n", "\n")
    private_key = load_pem_private_key(pem.encode(), password=None)
    return private_key.private_bytes(
        encoding=Encoding.DER,
        format=PrivateFormat.PKCS8,
        encryption_algorithm=NoEncryption(),
    )


def _new_connection() -> SnowflakeConnection:
    return snowflake.connector.connect(
        account=settings.snowflake_account,
        user=settings.snowflake_user,
        private_key=_load_private_key(),
        database=settings.snowflake_database,
        schema=settings.snowflake_schema,
        warehouse=settings.snowflake_warehouse,
        role=settings.snowflake_role,
        client_prefetch_threads=1,
        session_parameters={
            "QUERY_TAG": "service_bdc_api",
            "CLIENT_RESULT_CHUNK_SIZE": 1,   # min chunk size (MB) — reduces buffered result memory
            "RESULT_CACHE_ENABLED": "FALSE",  # don't cache results in the session
        },
    )


def get_connection() -> SnowflakeConnection:
    """Get a Snowflake connection, reusing thread-local connection if alive and not too old."""
    conn = getattr(_local, "conn", None)
    born = getattr(_local, "conn_born", 0)
    if conn is None or conn.is_closed() or (time.time() - born) > _CONNECTION_MAX_AGE:
        if conn and not conn.is_closed():
            try:
                conn.close()
            except Exception:
                pass
        _local.conn = _new_connection()
        _local.conn_born = time.time()
    return _local.conn


def _reset_connection() -> SnowflakeConnection:
    """Close stale connection and return a fresh one."""
    conn = getattr(_local, "conn", None)
    if conn:
        try:
            conn.close()
        except Exception:
            pass
    _local.conn = _new_connection()
    return _local.conn


@contextmanager
def get_cursor() -> Generator:
    """Context manager that yields a cursor, auto-reconnecting on expired sessions."""
    from snowflake.connector.network import ReauthenticationRequest

    # Validate connection before use — catches expired tokens after long idle periods
    conn = get_connection()
    try:
        ping = conn.cursor()
        ping.execute("SELECT 1")
        ping.close()
    except (ReauthenticationRequest, Exception):
        conn = _reset_connection()

    cursor = conn.cursor(snowflake.connector.DictCursor)
    try:
        yield cursor
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except (ReauthenticationRequest, Exception):
            _reset_connection()
        raise
    finally:
        try:
            cursor.close()
        except Exception:
            pass


def close_connection() -> None:
    """Close thread-local connection if open."""
    conn = getattr(_local, "conn", None)
    if conn and not conn.is_closed():
        conn.close()
        _local.conn = None
