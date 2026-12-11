"""GitHub OAuth authentication for the ReviewOps dashboard."""
from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.config import settings

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
SESSION_COOKIE = "reviewops_session"
STATE_COOKIE = "reviewops_oauth_state"
SESSION_ISSUER = "ai-code-review-assistant"
SESSION_SECONDS = 8 * 60 * 60
STATE_SECONDS = 5 * 60

_rate_lock = threading.Lock()
_rate_windows: dict[str, deque[float]] = defaultdict(deque)


def _secure_cookie() -> bool:
    return settings.environment.strip().lower() == "production"


def _session_secret() -> str:
    secret = settings.dashboard_session_secret
    if not secret or len(secret) < 32:
        raise HTTPException(
            status_code=503,
            detail="Dashboard authentication is not configured.",
        )
    return secret


def _allowlist() -> tuple[set[str], set[str]]:
    users = {
        item.strip().lstrip("@").lower()
        for item in settings.dashboard_allowed_github_users.split(",")
        if item.strip()
    }
    orgs = {
        item.strip().lstrip("@").lower()
        for item in settings.dashboard_allowed_github_orgs.split(",")
        if item.strip()
    }
    return users, orgs


def _rate_limit(request: Request, key: str, max_requests: int, window: int = 60) -> None:
    """Small per-process limiter for OAuth routes; shared deployments should also limit at the edge."""
    client_ip = request.client.host if request.client else "unknown"
    bucket_key = f"{key}:{client_ip}"
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_windows[bucket_key]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= max_requests:
            raise HTTPException(status_code=429, detail="Too many authentication attempts.")
        bucket.append(now)
        # Bound memory for long-running development processes.
        if len(_rate_windows) > 2048:
            stale_keys = [name for name, values in _rate_windows.items() if not values or now - values[-1] > window]
            for stale_key in stale_keys[:512]:
                _rate_windows.pop(stale_key, None)


def create_oauth_state_token(state: str, *, now: int | None = None) -> str:
    issued = int(now if now is not None else time.time())
    return jwt.encode(
        {
            "iss": SESSION_ISSUER,
            "purpose": "oauth-state",
            "state": state,
            "iat": issued,
            "exp": issued + STATE_SECONDS,
        },
        _session_secret(),
        algorithm="HS256",
    )


def validate_oauth_state(state: str, state_cookie: str) -> bool:
    try:
        claims = jwt.decode(
            state_cookie,
            _session_secret(),
            algorithms=["HS256"],
            issuer=SESSION_ISSUER,
            options={"require": ["exp", "iat", "iss", "purpose", "state"]},
            leeway=0,
        )
    except jwt.PyJWTError:
        return False
    if claims.get("purpose") != "oauth-state" or not isinstance(claims.get("state"), str):
        return False
    return hmac.compare_digest(claims["state"], state)


def create_session_token(user: dict, *, now: int | None = None) -> str:
    issued = int(now if now is not None else time.time())
    login = str(user.get("login") or "").strip()
    if not login:
        raise ValueError("GitHub user login is required")
    return jwt.encode(
        {
            "iss": SESSION_ISSUER,
            "sub": login.lower(),
            "login": login,
            "name": str(user.get("name") or login)[:255],
            "avatar_url": str(user.get("avatar_url") or "")[:2048],
            "iat": issued,
            "exp": issued + SESSION_SECONDS,
        },
        _session_secret(),
        algorithm="HS256",
    )


def read_session_token(token: str) -> dict | None:
    try:
        claims = jwt.decode(
            token,
            _session_secret(),
            algorithms=["HS256"],
            issuer=SESSION_ISSUER,
            options={"require": ["exp", "iat", "iss", "sub", "login"]},
        )
    except (jwt.PyJWTError, HTTPException):
        return None
    if not isinstance(claims.get("login"), str) or not claims["login"].strip():
        return None
    return {
        "login": claims["login"],
        "name": claims.get("name") or claims["login"],
        "avatar_url": claims.get("avatar_url") or None,
    }


def get_dashboard_user(
    request: Request,
    x_api_key: str | None = Header(default=None),
) -> dict:
    """Require an OAuth session; allow X-API-Key only in development."""
    session_cookie = request.cookies.get(SESSION_COOKIE)
    if session_cookie:
        user = read_session_token(session_cookie)
        if user:
            return user

    if settings.environment.strip().lower() == "development":
        expected = settings.api_access_token
        if expected and x_api_key and hmac.compare_digest(x_api_key, expected):
            return {"login": "local-development", "name": "Local development", "avatar_url": None}
    raise HTTPException(status_code=401, detail="Authentication required.")


async def _exchange_code_for_identity(code: str) -> tuple[dict, set[str]]:
    if not settings.github_oauth_client_id or not settings.github_oauth_client_secret:
        raise RuntimeError("OAuth is not configured")
    async with httpx.AsyncClient(timeout=12.0) as client:
        token_response = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.github_oauth_client_id,
                "client_secret": settings.github_oauth_client_secret,
                "code": code,
                "redirect_uri": settings.github_oauth_redirect_uri,
            },
        )
        token_response.raise_for_status()
        access_token = token_response.json().get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise RuntimeError("OAuth token exchange failed")
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        user_response = await client.get("https://api.github.com/user", headers=headers)
        user_response.raise_for_status()
        user = user_response.json()
        org_logins: set[str] = set()
        if _allowlist()[1]:
            org_response = await client.get(
                "https://api.github.com/user/orgs",
                headers=headers,
                params={"per_page": 100},
            )
            org_response.raise_for_status()
            org_logins = {
                str(org.get("login", "")).lower()
                for org in org_response.json()
                if isinstance(org, dict) and org.get("login")
            }
    return user, org_logins


def _is_allowed(user: dict, org_logins: set[str]) -> bool:
    allowed_users, allowed_orgs = _allowlist()
    if not allowed_users and not allowed_orgs:
        return False
    login = str(user.get("login") or "").lower()
    return login in allowed_users or bool(allowed_orgs.intersection(org_logins))


def _clear_state_cookie(response: Response) -> None:
    response.delete_cookie(
        STATE_COOKIE,
        path="/api/v1/auth",
        secure=_secure_cookie(),
        httponly=True,
        samesite="lax",
    )


@router.get("/github/login")
def github_login(request: Request) -> RedirectResponse:
    _rate_limit(request, "oauth-login", max_requests=20)
    users, orgs = _allowlist()
    if not users and not orgs:
        raise HTTPException(status_code=403, detail="Dashboard access is not configured.")
    if not settings.github_oauth_client_id or not settings.github_oauth_client_secret:
        raise HTTPException(status_code=503, detail="GitHub sign-in is not configured.")
    state = secrets.token_urlsafe(32)
    state_token = create_oauth_state_token(state)
    params = urlencode({
        "client_id": settings.github_oauth_client_id,
        "redirect_uri": settings.github_oauth_redirect_uri,
        "scope": "read:user read:org",
        "state": state,
    })
    response = RedirectResponse(f"https://github.com/login/oauth/authorize?{params}", status_code=302)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        STATE_COOKIE,
        state_token,
        max_age=STATE_SECONDS,
        httponly=True,
        secure=_secure_cookie(),
        samesite="lax",
        path="/api/v1/auth",
    )
    return response


@router.get("/github/callback")
async def github_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    _rate_limit(request, "oauth-callback", max_requests=30)
    cookie_state = request.cookies.get(STATE_COOKIE, "")
    if error or not code or not state or not cookie_state or not validate_oauth_state(state, cookie_state):
        raise HTTPException(status_code=400, detail="GitHub sign-in could not be completed.")
    try:
        user, organizations = await _exchange_code_for_identity(code)
    except Exception as exc:
        # Do not expose provider responses, access tokens or exception details.
        raise HTTPException(status_code=502, detail="GitHub sign-in could not be completed.") from exc
    if not _is_allowed(user, organizations):
        raise HTTPException(status_code=403, detail="This GitHub account is not authorized.")
    try:
        session_token = create_session_token(user)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="GitHub sign-in could not be completed.") from exc

    response = RedirectResponse(settings.dashboard_url.rstrip("/") + "/", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=_secure_cookie(),
        samesite="lax",
        path="/",
    )
    _clear_state_cookie(response)
    return response


@router.get("/me")
def current_user(request: Request, response: Response) -> dict:
    _rate_limit(request, "oauth-me", max_requests=300)
    response.headers["Cache-Control"] = "no-store"
    user = read_session_token(request.cookies.get(SESSION_COOKIE, ""))
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    _rate_limit(request, "oauth-logout", max_requests=30)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=_secure_cookie(),
        httponly=True,
        samesite="lax",
    )
    _clear_state_cookie(response)
    return {"status": "signed_out"}
