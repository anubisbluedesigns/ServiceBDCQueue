from datetime import datetime, timedelta
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from .config import get_settings
from .db import get_cursor

settings = get_settings()
bearer_scheme = HTTPBearer()


def create_jwt(agent_id: int, email: str, role: str, store_id: Optional[int], is_spanish: bool = False) -> str:
    payload = {
        "sub": str(agent_id),
        "email": email,
        "role": role,
        "store_id": store_id,
        "is_spanish": is_spanish,
        "exp": datetime.utcnow() + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_jwt(token: str) -> dict:
    try:
        return jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )


def verify_google_token(google_id_token: str) -> dict:
    """Verify Google ID token and return user info."""
    try:
        info = id_token.verify_oauth2_token(
            google_id_token,
            google_requests.Request(),
            settings.google_client_id,
        )
        return info
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token",
        )


def get_agent_by_email(email: str) -> Optional[dict]:
    """Look up agent in the database by email."""
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT a.agent_id, a.first_name, a.last_name, a.email,
                   a.role, a.store_id, a.is_spanish, a.is_active,
                   s.store_code, s.store_name
            FROM   agents a
            LEFT JOIN stores s ON a.store_id = s.store_id
            WHERE  a.email = %s AND a.is_active = TRUE
            """,
            (email,),
        )
        return cur.fetchone()


# ── Dependency injected into protected routes ──────────────────────────────

def get_current_agent(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> dict:
    """FastAPI dependency — validates JWT and returns agent payload."""
    return decode_jwt(credentials.credentials)


def require_role(*roles: str):
    """Dependency factory — restricts endpoint to specific roles."""
    def _check(agent: dict = Depends(get_current_agent)) -> dict:
        if agent["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of: {', '.join(roles)}",
            )
        return agent
    return _check


# Role shorthand dependencies
require_agent       = require_role("agent", "lead", "asst_manager", "manager")
require_lead        = require_role("lead", "asst_manager", "manager")
require_manager     = require_role("lead", "asst_manager", "manager")
require_full_manager = require_role("manager")
