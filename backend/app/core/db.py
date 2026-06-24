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
from .config import get_settings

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


def get_connection() -> SnowflakeConnection:
    """Get a Snowflake connection, reusing thread-local connection if alive."""
    conn = getattr(_local, "conn", None)
    if conn is None or conn.is_closed():
        _local.conn = snowflake.connector.connect(
            account=settings.snowflake_account,
            user=settings.snowflake_user,
            private_key=_load_private_key(),
            database=settings.snowflake_database,
            schema=settings.snowflake_schema,
            warehouse=settings.snowflake_warehouse,
            role=settings.snowflake_role,
            session_parameters={"QUERY_TAG": "service_bdc_api"},
        )
    return _local.conn


@contextmanager
def get_cursor() -> Generator:
    """Context manager that yields a cursor and handles cleanup."""
    conn = get_connection()
    cursor = conn.cursor(snowflake.connector.DictCursor)
    try:
        yield cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def close_connection() -> None:
    """Close thread-local connection if open."""
    conn = getattr(_local, "conn", None)
    if conn and not conn.is_closed():
        conn.close()
        _local.conn = None
