from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from google_auth_oauthlib.flow import Flow
from ..core.auth import verify_google_token, get_agent_by_email, create_jwt, get_current_agent
from ..core.config import get_settings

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
        agent_id=agent["AGENT_ID"],
        email=agent["EMAIL"],
        role=agent["ROLE"],
        store_id=agent["STORE_ID"],
    )

    return LoginResponse(
        access_token=token,
        agent_id=agent["AGENT_ID"],
        name=f"{agent['FIRST_NAME']} {agent['LAST_NAME']}",
        email=agent["EMAIL"],
        role=agent["ROLE"],
        store_id=agent["STORE_ID"],
        store_name=agent["STORE_NAME"],
        store_code=agent["STORE_CODE"],
        is_spanish=agent["IS_SPANISH"],
    )


@router.get("/me")
def get_me(agent: dict = Depends(get_current_agent)):
    """
    Returns current agent info from JWT.
    Frontend calls this on load to verify session is still valid.
    """
    return agent
