from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from google_auth_oauthlib.flow import Flow
from ..core.auth import verify_google_token, get_agent_by_email, create_jwt, get_current_agent, require_manager
from ..core.config import get_settings
from ..core.db import get_cursor

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]


class GoogleTokenRequest(BaseModel):
    id_token: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    agent_id: int
    name: str
    email: str
    role: str
    store_id: int | None
    store_name: str | None
    store_code: str | None
    is_spanish: bool


@router.get("/login")
def login_redirect():
    """Redirect browser to Google OAuth consent screen."""
    flow = Flow.from_client_config(
        {
            "web": {
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uris": [settings.google_redirect_uri],
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        },
        scopes=GOOGLE_SCOPES,
    )
    flow.redirect_uri = settings.google_redirect_uri
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="select_account",
    )
    return RedirectResponse(auth_url)


@router.post("/google", response_model=LoginResponse)
def google_login(body: GoogleTokenRequest):
    """
    Frontend exchanges Google ID token for a BDC JWT.
    Called after Google Sign-In completes on the Next.js side.
    """
    user_info = verify_google_token(body.id_token)
    email = user_info.get("email", "").lower()

    if not user_info.get("email_verified"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account email not verified",
        )

    agent = get_agent_by_email(email)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active BDC account found for this Google account. Contact your manager.",
        )

    token = create_jwt(
        agent_id=agent["agent_id"],
        email=agent["email"],
        role=agent["role"],
        store_id=agent["store_id"],
        is_spanish=bool(agent["is_spanish"]),
    )

    return LoginResponse(
        access_token=token,
        agent_id=agent["agent_id"],
        name=f"{agent['first_name']} {agent['last_name']}",
        email=agent["email"],
        role=agent["role"],
        store_id=agent["store_id"],
        store_name=agent["store_name"],
        store_code=agent["store_code"],
        is_spanish=agent["is_spanish"],
    )


@router.get("/me")
def get_me(agent: dict = Depends(get_current_agent)):
    """
    Returns current agent info from JWT.
    Frontend calls this on load to verify session is still valid.
    """
    return agent


@router.get("/stores")
def get_stores(agent: dict = Depends(get_current_agent)):
    """Returns all active stores — used by managers for the store switcher."""
    with get_cursor() as cur:
        cur.execute(
            "SELECT store_id, store_name, store_code FROM stores ORDER BY store_id"
        )
        return [dict(r) for r in cur.fetchall()]


class SwitchStoreRequest(BaseModel):
    store_id: int


@router.post("/switch-store", response_model=LoginResponse)
def switch_store(body: SwitchStoreRequest, agent: dict = Depends(require_manager)):
    """Issues a new JWT scoped to a different store. Managers only."""
    with get_cursor() as cur:
        cur.execute(
            "SELECT store_id, store_name, store_code FROM stores WHERE store_id = %s",
            (body.store_id,),
        )
        store = cur.fetchone()
        if not store:
            raise HTTPException(status_code=404, detail="Store not found")
        cur.execute(
            "SELECT is_spanish FROM agents WHERE agent_id = %s",
            (int(agent["sub"]),),
        )
        agent_row = cur.fetchone()

    token = create_jwt(
        agent_id=int(agent["sub"]),
        email=agent["email"],
        role=agent["role"],
        store_id=body.store_id,
        is_spanish=bool(agent_row["is_spanish"]) if agent_row else False,
    )

    return LoginResponse(
        access_token=token,
        agent_id=int(agent["sub"]),
        name=agent.get("name", ""),
        email=agent["email"],
        role=agent["role"],
        store_id=body.store_id,
        store_name=store["store_name"],
        store_code=store["store_code"],
        is_spanish=agent.get("is_spanish", False),
    )
