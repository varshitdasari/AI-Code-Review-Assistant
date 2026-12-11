"""Private workspace bootstrap, invitation and account authentication endpoints.

The existing Phase 5 GitHub OAuth endpoints remain unchanged. These endpoints
create database-backed workspace sessions; global dashboard/CI authorization is
intentionally switched in Phase 3 of the workspace rollout, after all routes
have server-side role checks.
"""
from __future__ import annotations

import hmac
import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Generator

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import (
    Workspace,
    WorkspaceAuditLog,
    WorkspaceAuthChallenge,
    WorkspaceInvitation,
    WorkspaceMembership,
    WorkspaceRecoveryCode,
    WorkspaceSession,
    WorkspaceUser,
)
from app.database.session import SessionLocal
from app.services.workspace_security import (
    create_recovery_codes,
    create_totp_secret,
    create_workspace_auth_ticket,
    decrypt_totp_secret,
    encrypt_totp_secret,
    hash_password,
    hash_token,
    make_totp_uri,
    matched_totp_step,
    new_opaque_token,
    read_workspace_auth_ticket,
    session_expiry,
    verify_password,
)

router = APIRouter(prefix="/api/v1/workspace-auth", tags=["private workspace authentication"])
SESSION_COOKIE = "workspace_session"
CSRF_COOKIE = "workspace_csrf"
SESSION_ISSUER = "ai-code-review-assistant-workspace-session"
ROLE_CHOICES = {"owner", "workspace_admin", "reviewer", "viewer"}
INVITABLE_ROLES = {"workspace_admin", "reviewer", "viewer"}

_rate_lock = threading.Lock()
_rate_windows: dict[str, deque[float]] = defaultdict(deque)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _secure_cookie() -> bool:
    return settings.environment.strip().lower() == "production"


def _rate_limit(request: Request, bucket: str, limit: int, window: int = 60) -> None:
    """Per-process safety limiter; also configure a shared edge limiter in production."""
    ip = request.client.host if request.client else "unknown"
    key = f"{bucket}:{ip}"
    now = time.monotonic()
    with _rate_lock:
        events = _rate_windows[key]
        while events and now - events[0] > window:
            events.popleft()
        if len(events) >= limit:
            raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
        events.append(now)
        if len(_rate_windows) > 2048:
            stale = [name for name, values in _rate_windows.items() if not values or now - values[-1] > window]
            for name in stale[:512]:
                _rate_windows.pop(name, None)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@dataclass(frozen=True)
class WorkspacePrincipal:
    user: WorkspaceUser
    membership: WorkspaceMembership
    workspace: Workspace
    session: WorkspaceSession
    db: Session


def get_workspace_principal(
    request: Request,
    db: Session = Depends(get_db),
) -> WorkspacePrincipal:
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    workspace_session = db.scalar(
        select(WorkspaceSession).where(WorkspaceSession.token_hash == hash_token(raw_token))
    )
    now = _now()
    if (
        workspace_session is None
        or workspace_session.revoked_at is not None
        or _as_utc(workspace_session.expires_at) <= now
    ):
        raise HTTPException(status_code=401, detail="Authentication required.")

    user = db.get(WorkspaceUser, workspace_session.user_id)
    workspace = db.get(Workspace, workspace_session.workspace_id)
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_session.workspace_id,
            WorkspaceMembership.user_id == workspace_session.user_id,
            WorkspaceMembership.status == "active",
        )
    )
    if user is None or not user.is_active or workspace is None or not workspace.is_active or membership is None:
        workspace_session.revoked_at = now
        db.commit()
        raise HTTPException(status_code=401, detail="Authentication required.")

    # Update last-seen at most once every five minutes to avoid a DB write per request.
    last_seen = _as_utc(workspace_session.last_seen_at)
    if now - last_seen >= timedelta(minutes=5):
        workspace_session.last_seen_at = now
        db.commit()
    return WorkspacePrincipal(user, membership, workspace, workspace_session, db)


def _require_csrf(request: Request, principal: WorkspacePrincipal) -> None:
    cookie_value = request.cookies.get(CSRF_COOKIE, "")
    header_value = request.headers.get("X-CSRF-Token", "")
    if (
        not cookie_value
        or not header_value
        or not hmac.compare_digest(cookie_value, header_value)
        or not hmac.compare_digest(hash_token(header_value), principal.session.csrf_token_hash)
    ):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")


def _require_manager(principal: WorkspacePrincipal, *, requested_role: str | None = None) -> None:
    role = principal.membership.role
    if role not in {"owner", "workspace_admin"}:
        raise HTTPException(status_code=403, detail="Workspace administrator access required.")
    if role == "workspace_admin" and requested_role == "workspace_admin":
        raise HTTPException(status_code=403, detail="Only the workspace owner can invite administrators.")


def _require_owner(principal: WorkspacePrincipal) -> None:
    if principal.membership.role != "owner":
        raise HTTPException(status_code=403, detail="Workspace owner access required.")


def _audit(
    db: Session,
    workspace_id: int,
    action: str,
    *,
    actor_user_id: int | None = None,
    target_type: str | None = None,
    target_id: str | int | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        WorkspaceAuditLog(
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            details=json.dumps(details or {}, separators=(",", ":"))[:4000],
        )
    )


def _normalize_email(value: str) -> str:
    email = value.strip().casefold()
    if len(email) > 320 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Enter a valid email address.")
    return email


def _normalize_username(value: str) -> str:
    username = value.strip().casefold()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", username):
        raise ValueError("Username must be 3–64 characters using letters, numbers, dots, underscores or hyphens.")
    return username


def _ticket_from_request(request: Request) -> dict:
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="A valid short-lived MFA ticket is required.")
    claims = read_workspace_auth_ticket(token)
    if not claims:
        raise HTTPException(status_code=401, detail="MFA ticket is invalid or expired.")
    claims["token_hash"] = hash_token(token)
    return claims


def _ticket_user(db: Session, claims: dict, required_purpose: str | None = None):
    if required_purpose and claims["purpose"] != required_purpose:
        raise HTTPException(status_code=401, detail="MFA ticket has the wrong purpose.")
    challenge = db.scalar(
        select(WorkspaceAuthChallenge).where(
            WorkspaceAuthChallenge.token_hash == claims["token_hash"],
            WorkspaceAuthChallenge.user_id == claims["user_id"],
            WorkspaceAuthChallenge.workspace_id == claims["workspace_id"],
            WorkspaceAuthChallenge.purpose == claims["purpose"],
            WorkspaceAuthChallenge.consumed_at.is_(None),
            WorkspaceAuthChallenge.expires_at > _now(),
        ).with_for_update()
    )
    if challenge is None:
        raise HTTPException(status_code=401, detail="MFA ticket is invalid, expired or already used.")
    user = db.scalar(
        select(WorkspaceUser).where(WorkspaceUser.id == claims["user_id"]).with_for_update()
    )
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.user_id == claims["user_id"],
            WorkspaceMembership.workspace_id == claims["workspace_id"],
            WorkspaceMembership.status == "active",
        )
    )
    workspace = db.get(Workspace, claims["workspace_id"])
    if user is None or not user.is_active or membership is None or workspace is None or not workspace.is_active:
        raise HTTPException(status_code=401, detail="MFA ticket is invalid or expired.")
    return user, membership, workspace


def _issue_mfa_ticket(db: Session, user_id: int, workspace_id: int, purpose: str) -> str:
    ticket = create_workspace_auth_ticket(user_id, workspace_id, purpose=purpose, lifetime_seconds=600)
    claims = read_workspace_auth_ticket(ticket)
    if not claims:
        raise RuntimeError("Could not create a valid MFA ticket.")
    db.add(WorkspaceAuthChallenge(
        user_id=user_id,
        workspace_id=workspace_id,
        purpose=purpose,
        token_hash=hash_token(ticket),
        expires_at=datetime.fromtimestamp(claims["expires_at"], tz=timezone.utc),
    ))
    return ticket


def _set_session_cookies(response: Response, raw_session: str, csrf_token: str) -> None:
    minutes = max(15, min(settings.workspace_session_minutes, 10080))
    response.set_cookie(
        SESSION_COOKIE,
        raw_session,
        max_age=minutes * 60,
        httponly=True,
        secure=_secure_cookie(),
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=minutes * 60,
        httponly=False,
        secure=_secure_cookie(),
        samesite="lax",
        path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=_secure_cookie(), httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=_secure_cookie(), httponly=False, samesite="lax")


def _start_session(
    db: Session,
    user: WorkspaceUser,
    workspace: Workspace,
    request: Request,
    response: Response,
) -> tuple[str, str, WorkspaceSession]:
    raw_token = new_opaque_token()
    csrf_token = secrets.token_urlsafe(32)
    row = WorkspaceSession(
        user_id=user.id,
        workspace_id=workspace.id,
        token_hash=hash_token(raw_token),
        csrf_token_hash=hash_token(csrf_token),
        expires_at=session_expiry(),
        last_seen_at=_now(),
        user_agent=(request.headers.get("user-agent") or "")[:512] or None,
    )
    db.add(row)
    user.last_login_at = _now()
    db.flush()
    _audit(db, workspace.id, "user.login", actor_user_id=user.id, target_type="user", target_id=user.id)
    db.commit()
    _set_session_cookies(response, raw_token, csrf_token)
    return raw_token, csrf_token, row


class BootstrapRequest(BaseModel):
    workspace_name: str = Field(min_length=2, max_length=160)
    owner_username: str = Field(min_length=3, max_length=64)
    owner_email: str = Field(min_length=6, max_length=320)
    owner_display_name: str = Field(min_length=2, max_length=120)
    owner_password: str = Field(min_length=12, max_length=128)

    @field_validator("owner_username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return _normalize_username(value)

    @field_validator("owner_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("owner_password")
    @classmethod
    def validate_owner_password(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must contain at least one letter and one number.")
        return value

    @field_validator("owner_display_name", "workspace_name")
    @classmethod
    def trim_names(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value


class LoginRequest(BaseModel):
    username_or_email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class MfaVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=64)


class InviteRequest(BaseModel):
    email: str = Field(min_length=6, max_length=320)
    role: str = Field(default="viewer", pattern="^(workspace_admin|reviewer|viewer)$")

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return _normalize_username(value)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must contain at least one letter and one number.")
        return value

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Display name cannot be blank.")
        return value


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class RecoveryCodeRotateRequest(BaseModel):
    code: str = Field(min_length=6, max_length=64)


@router.post("/bootstrap", status_code=status.HTTP_201_CREATED)
def bootstrap_owner(
    payload: BootstrapRequest,
    request: Request,
    x_workspace_bootstrap_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    _rate_limit(request, "workspace-bootstrap", 5, 300)
    expected = settings.workspace_bootstrap_token
    if not expected or len(expected) < 32:
        raise HTTPException(status_code=503, detail="Workspace bootstrap is not configured.")
    if not x_workspace_bootstrap_token or not hmac.compare_digest(x_workspace_bootstrap_token, expected):
        raise HTTPException(status_code=401, detail="Invalid bootstrap credentials.")
    if db.scalar(select(Workspace.id).limit(1)) is not None:
        raise HTTPException(status_code=409, detail="Workspace setup has already been completed.")
    if len(settings.workspace_auth_secret) < 32 or not settings.workspace_encryption_key:
        raise HTTPException(status_code=503, detail="Workspace authentication and encryption secrets are not configured.")

    workspace = Workspace(name=payload.workspace_name, slug="company", is_active=True)
    owner = WorkspaceUser(
        username=payload.owner_username,
        email=payload.owner_email,
        display_name=payload.owner_display_name,
        password_hash=hash_password(payload.owner_password),
        is_active=True,
    )
    try:
        db.add(workspace)
        db.flush()
        db.add(owner)
        db.flush()
        db.add(WorkspaceMembership(workspace_id=workspace.id, user_id=owner.id, role="owner", status="active"))
        _audit(db, workspace.id, "workspace.created", actor_user_id=owner.id, target_type="workspace", target_id=workspace.id)
        _audit(db, workspace.id, "owner.created", actor_user_id=owner.id, target_type="user", target_id=owner.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Workspace setup has already been completed or the account is already registered.") from exc
    return {
        "status": "created",
        "workspace": {"id": workspace.id, "name": workspace.name, "slug": workspace.slug},
        "owner": {"id": owner.id, "username": owner.username, "email": owner.email},
        "next_step": "Sign in with the owner account and complete authenticator-app MFA enrollment.",
    }


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    _rate_limit(request, "workspace-login", 10)
    if len(settings.workspace_auth_secret) < 32:
        raise HTTPException(status_code=503, detail="Workspace authentication is not configured.")
    identifier = payload.username_or_email.strip().casefold()
    _rate_limit(request, f"workspace-login-account:{identifier[:320]}", 8)
    user = db.scalar(
        select(WorkspaceUser).where(
            or_(WorkspaceUser.username == identifier, WorkspaceUser.email == identifier)
        )
    )
    # Use the same public response for unknown users and incorrect passwords.
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    membership = db.scalar(
        select(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .where(
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.status == "active",
            Workspace.is_active.is_(True),
        )
        .order_by(WorkspaceMembership.id.asc())
        .limit(1)
    )
    if membership is None:
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    purpose = "mfa_login" if user.mfa_enabled else "mfa_setup"
    ticket = _issue_mfa_ticket(db, user.id, membership.workspace_id, purpose)
    _audit(db, membership.workspace_id, "user.password_verified", actor_user_id=user.id, target_type="user", target_id=user.id)
    db.commit()
    return {
        "status": "mfa_required" if user.mfa_enabled else "mfa_setup_required",
        "mfa_ticket": ticket,
        "expires_in_seconds": 600,
        "message": "Verify your authenticator code." if user.mfa_enabled else "Set up an authenticator app to finish signing in.",
    }


@router.post("/mfa/setup")
def setup_mfa(request: Request, db: Session = Depends(get_db)) -> dict:
    _rate_limit(request, "workspace-mfa-setup", 10)
    claims = _ticket_from_request(request)
    user, _, _ = _ticket_user(db, claims, "mfa_setup")
    if user.mfa_enabled:
        raise HTTPException(status_code=409, detail="MFA is already enabled for this account.")
    if user.mfa_pending_secret_encrypted:
        secret = decrypt_totp_secret(user.mfa_pending_secret_encrypted)
    else:
        secret = create_totp_secret()
        user.mfa_pending_secret_encrypted = encrypt_totp_secret(secret)
        db.commit()
    return {
        "status": "setup_pending",
        "manual_secret": secret,
        "otpauth_uri": make_totp_uri(secret, user.username),
        "algorithm": "SHA1",
        "digits": 6,
        "period_seconds": 30,
        "expires_in_seconds": max(0, claims["expires_at"] - int(time.time())),
    }


@router.post("/mfa/verify")
def verify_mfa(
    payload: MfaVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    _rate_limit(request, "workspace-mfa-verify", 8)
    claims = _ticket_from_request(request)
    user, membership, workspace = _ticket_user(db, claims)
    now = _now()
    new_recovery_codes: list[str] | None = None

    if claims["purpose"] == "mfa_setup":
        if user.mfa_enabled or not user.mfa_pending_secret_encrypted:
            raise HTTPException(status_code=409, detail="MFA setup is not pending for this account.")
        secret = decrypt_totp_secret(user.mfa_pending_secret_encrypted)
        matched_step = matched_totp_step(secret, payload.code, at=now)
        if matched_step is None:
            raise HTTPException(status_code=401, detail="Invalid authenticator code.")
        user.mfa_secret_encrypted = user.mfa_pending_secret_encrypted
        user.mfa_pending_secret_encrypted = None
        user.mfa_enabled = True
        user.mfa_last_used_step = matched_step
        new_recovery_codes = create_recovery_codes(10)
        for code in new_recovery_codes:
            db.add(WorkspaceRecoveryCode(user_id=user.id, code_hash=hash_token(code)))
        _audit(db, workspace.id, "user.mfa_enabled", actor_user_id=user.id, target_type="user", target_id=user.id)
    else:
        if claims["purpose"] != "mfa_login" or not user.mfa_enabled or not user.mfa_secret_encrypted:
            raise HTTPException(status_code=401, detail="MFA verification is not available for this account.")
        secret = decrypt_totp_secret(user.mfa_secret_encrypted)
        matched_step = matched_totp_step(secret, payload.code, at=now, last_used_step=user.mfa_last_used_step)
        if matched_step is not None:
            user.mfa_last_used_step = matched_step
        else:
            recovery_hash = hash_token(payload.code.strip().upper())
            recovery = db.scalar(
                select(WorkspaceRecoveryCode)
                .where(
                    WorkspaceRecoveryCode.user_id == user.id,
                    WorkspaceRecoveryCode.code_hash == recovery_hash,
                    WorkspaceRecoveryCode.used_at.is_(None),
                )
                .with_for_update()
            )
            if recovery is None:
                raise HTTPException(status_code=401, detail="Invalid authenticator or recovery code.")
            recovery.used_at = now
            _audit(db, workspace.id, "user.recovery_code_used", actor_user_id=user.id, target_type="user", target_id=user.id)

    challenge = db.scalar(
        select(WorkspaceAuthChallenge).where(WorkspaceAuthChallenge.token_hash == claims["token_hash"])
    )
    if challenge is None or challenge.consumed_at is not None:
        raise HTTPException(status_code=401, detail="MFA ticket is invalid or already used.")
    challenge.consumed_at = now
    raw_session, csrf_token, session_row = _start_session(db, user, workspace, request, response)
    result = {
        "status": "authenticated",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "display_name": user.display_name,
        },
        "workspace": {"id": workspace.id, "name": workspace.name, "slug": workspace.slug},
        "role": membership.role,
        "mfa_enabled": True,
        "csrf_token": csrf_token,
        "session_expires_at": session_row.expires_at.isoformat(),
    }
    if new_recovery_codes is not None:
        result["recovery_codes"] = new_recovery_codes
        result["recovery_codes_notice"] = "Save these codes securely. They are shown only once."
    return result


@router.post("/invitations/accept", status_code=status.HTTP_201_CREATED)
def accept_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    _rate_limit(request, "workspace-invite-accept", 10)
    invite = db.scalar(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.token_hash == hash_token(payload.token))
        .with_for_update()
    )
    now = _now()
    invite_workspace = db.get(Workspace, invite.workspace_id) if invite is not None else None
    if (
        invite is None
        or invite_workspace is None
        or not invite_workspace.is_active
        or invite.accepted_at is not None
        or invite.revoked_at is not None
        or _as_utc(invite.expires_at) <= now
    ):
        raise HTTPException(status_code=400, detail="Invitation is invalid or expired.")
    if db.scalar(select(WorkspaceUser.id).where(WorkspaceUser.email == invite.email)) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = WorkspaceUser(
        username=payload.username,
        email=invite.email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    try:
        db.add(user)
        db.flush()
        db.add(WorkspaceMembership(
            workspace_id=invite.workspace_id,
            user_id=user.id,
            role=invite.role,
            status="active",
        ))
        invite.accepted_at = now
        _audit(db, invite.workspace_id, "invitation.accepted", actor_user_id=user.id, target_type="user", target_id=user.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email is already registered.") from exc
    return {
        "status": "account_created",
        "user": {"id": user.id, "username": user.username, "email": user.email},
        "role": invite.role,
        "next_step": "Sign in and complete authenticator-app MFA enrollment.",
    }


@router.get("/me")
def current_user(principal: WorkspacePrincipal = Depends(get_workspace_principal)) -> dict:
    return {
        "user": {
            "id": principal.user.id,
            "username": principal.user.username,
            "email": principal.user.email,
            "display_name": principal.user.display_name,
            "mfa_enabled": principal.user.mfa_enabled,
            "last_login_at": principal.user.last_login_at.isoformat() if principal.user.last_login_at else None,
        },
        "workspace": {"id": principal.workspace.id, "name": principal.workspace.name, "slug": principal.workspace.slug},
        "role": principal.membership.role,
        "session_expires_at": principal.session.expires_at.isoformat(),
        "session_id": principal.session.id,
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    principal.session.revoked_at = _now()
    _audit(principal.db, principal.workspace.id, "user.logout", actor_user_id=principal.user.id, target_type="session", target_id=principal.session.id)
    principal.db.commit()
    _clear_session_cookies(response)
    return {"status": "logged_out"}


@router.post("/password/change")
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    if not verify_password(payload.current_password, principal.user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    try:
        principal.user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    now = _now()
    principal.db.query(WorkspaceSession).filter(
        WorkspaceSession.user_id == principal.user.id,
        WorkspaceSession.revoked_at.is_(None),
        WorkspaceSession.id != principal.session.id,
    ).update({WorkspaceSession.revoked_at: now}, synchronize_session=False)
    raw_session = new_opaque_token()
    csrf_token = secrets.token_urlsafe(32)
    principal.session.token_hash = hash_token(raw_session)
    principal.session.csrf_token_hash = hash_token(csrf_token)
    principal.session.expires_at = session_expiry(now=now)
    principal.session.last_seen_at = now
    _audit(principal.db, principal.workspace.id, "user.password_changed", actor_user_id=principal.user.id, target_type="user", target_id=principal.user.id)
    principal.db.commit()
    _set_session_cookies(response, raw_session, csrf_token)
    return {"status": "password_changed", "other_sessions_revoked": True, "csrf_token": csrf_token}


@router.get("/sessions")
def list_sessions(principal: WorkspacePrincipal = Depends(get_workspace_principal)) -> dict:
    rows = principal.db.scalars(
        select(WorkspaceSession)
        .where(WorkspaceSession.user_id == principal.user.id, WorkspaceSession.revoked_at.is_(None))
        .order_by(WorkspaceSession.created_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "created_at": row.created_at.isoformat(),
                "last_seen_at": row.last_seen_at.isoformat(),
                "expires_at": row.expires_at.isoformat(),
                "user_agent": row.user_agent,
                "current": row.id == principal.session.id,
            }
            for row in rows
        ]
    }


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: int,
    request: Request,
    response: Response,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    session_row = principal.db.scalar(
        select(WorkspaceSession).where(
            WorkspaceSession.id == session_id,
            WorkspaceSession.user_id == principal.user.id,
            WorkspaceSession.revoked_at.is_(None),
        )
    )
    if session_row is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    session_row.revoked_at = _now()
    _audit(principal.db, principal.workspace.id, "session.revoked", actor_user_id=principal.user.id, target_type="session", target_id=session_row.id)
    principal.db.commit()
    if session_row.id == principal.session.id:
        _clear_session_cookies(response)
    return {"status": "revoked"}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(
    request: Request,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    now = _now()
    count = principal.db.query(WorkspaceSession).filter(
        WorkspaceSession.user_id == principal.user.id,
        WorkspaceSession.id != principal.session.id,
        WorkspaceSession.revoked_at.is_(None),
    ).update({WorkspaceSession.revoked_at: now}, synchronize_session=False)
    _audit(principal.db, principal.workspace.id, "sessions.others_revoked", actor_user_id=principal.user.id, target_type="user", target_id=principal.user.id, details={"count": count})
    principal.db.commit()
    return {"status": "revoked", "sessions_revoked": count}


@router.post("/mfa/recovery-codes/rotate")
def rotate_recovery_codes(
    payload: RecoveryCodeRotateRequest,
    request: Request,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    if not principal.user.mfa_secret_encrypted:
        raise HTTPException(status_code=409, detail="MFA is not configured.")
    secret = decrypt_totp_secret(principal.user.mfa_secret_encrypted)
    step = matched_totp_step(
        secret,
        payload.code,
        last_used_step=principal.user.mfa_last_used_step,
    )
    if step is None:
        raise HTTPException(status_code=401, detail="Invalid or previously used authenticator code.")
    principal.user.mfa_last_used_step = step
    principal.db.query(WorkspaceRecoveryCode).filter(
        WorkspaceRecoveryCode.user_id == principal.user.id,
        WorkspaceRecoveryCode.used_at.is_(None),
    ).delete(synchronize_session=False)
    codes = create_recovery_codes(10)
    for code in codes:
        principal.db.add(WorkspaceRecoveryCode(user_id=principal.user.id, code_hash=hash_token(code)))
    _audit(principal.db, principal.workspace.id, "user.recovery_codes_rotated", actor_user_id=principal.user.id, target_type="user", target_id=principal.user.id)
    principal.db.commit()
    return {"recovery_codes": codes, "notice": "These codes are shown only once. Store them securely."}


@router.get("/members")
def list_members(principal: WorkspacePrincipal = Depends(get_workspace_principal)) -> dict:
    _require_manager(principal)
    rows = principal.db.execute(
        select(WorkspaceMembership, WorkspaceUser)
        .join(WorkspaceUser, WorkspaceUser.id == WorkspaceMembership.user_id)
        .where(WorkspaceMembership.workspace_id == principal.workspace.id)
        .order_by(WorkspaceUser.username.asc())
    ).all()
    return {
        "items": [
            {
                "user_id": user.id,
                "username": user.username,
                "email": user.email,
                "display_name": user.display_name,
                "role": membership.role,
                "membership_status": membership.status,
                "account_active": user.is_active,
                "mfa_enabled": user.mfa_enabled,
                "created_at": membership.created_at.isoformat(),
                "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
            }
            for membership, user in rows
        ]
    }


@router.post("/invitations", status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: InviteRequest,
    request: Request,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    _require_manager(principal, requested_role=payload.role)
    if payload.role not in INVITABLE_ROLES:
        raise HTTPException(status_code=422, detail="Invalid invitation role.")
    if principal.db.scalar(select(WorkspaceUser.id).where(WorkspaceUser.email == payload.email)) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    pending = principal.db.scalar(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.workspace_id == principal.workspace.id,
            WorkspaceInvitation.email == payload.email,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > _now(),
        )
    )
    if pending is not None:
        raise HTTPException(status_code=409, detail="A pending invitation already exists. Revoke or resend it first.")
    raw_token = new_opaque_token()
    expires = _now() + timedelta(hours=max(1, min(settings.workspace_invitation_hours, 720)))
    invite = WorkspaceInvitation(
        workspace_id=principal.workspace.id,
        invited_by_user_id=principal.user.id,
        email=payload.email,
        role=payload.role,
        token_hash=hash_token(raw_token),
        expires_at=expires,
    )
    principal.db.add(invite)
    principal.db.flush()
    _audit(principal.db, principal.workspace.id, "invitation.created", actor_user_id=principal.user.id, target_type="invitation", target_id=invite.id, details={"email": payload.email, "role": payload.role})
    principal.db.commit()
    return {
        "id": invite.id,
        "email": invite.email,
        "role": invite.role,
        "expires_at": invite.expires_at.isoformat(),
        "invitation_token": raw_token,
        "token_notice": "Copy this token now. It cannot be retrieved later; only its hash is stored.",
    }


@router.get("/invitations")
def list_invitations(principal: WorkspacePrincipal = Depends(get_workspace_principal)) -> dict:
    _require_manager(principal)
    rows = principal.db.scalars(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.workspace_id == principal.workspace.id)
        .order_by(WorkspaceInvitation.created_at.desc())
        .limit(200)
    ).all()
    now = _now()
    return {
        "items": [
            {
                "id": row.id,
                "email": row.email,
                "role": row.role,
                "created_at": row.created_at.isoformat(),
                "expires_at": row.expires_at.isoformat(),
                "status": "accepted" if row.accepted_at else "revoked" if row.revoked_at else "expired" if _as_utc(row.expires_at) <= now else "pending",
            }
            for row in rows
        ]
    }


@router.post("/invitations/{invitation_id}/resend")
def resend_invitation(
    invitation_id: int,
    request: Request,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    invite = principal.db.scalar(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.id == invitation_id,
            WorkspaceInvitation.workspace_id == principal.workspace.id,
        ).with_for_update()
    )
    if invite is None or invite.accepted_at is not None or invite.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Pending invitation not found.")
    _require_manager(principal, requested_role=invite.role)
    raw_token = new_opaque_token()
    invite.token_hash = hash_token(raw_token)
    invite.expires_at = _now() + timedelta(hours=max(1, min(settings.workspace_invitation_hours, 720)))
    _audit(principal.db, principal.workspace.id, "invitation.resent", actor_user_id=principal.user.id, target_type="invitation", target_id=invite.id)
    principal.db.commit()
    return {"id": invite.id, "email": invite.email, "role": invite.role, "expires_at": invite.expires_at.isoformat(), "invitation_token": raw_token}


@router.delete("/invitations/{invitation_id}")
def revoke_invitation(
    invitation_id: int,
    request: Request,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    invite = principal.db.scalar(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.id == invitation_id,
            WorkspaceInvitation.workspace_id == principal.workspace.id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
    )
    if invite is None:
        raise HTTPException(status_code=404, detail="Pending invitation not found.")
    _require_manager(principal, requested_role=invite.role)
    invite.revoked_at = _now()
    _audit(principal.db, principal.workspace.id, "invitation.revoked", actor_user_id=principal.user.id, target_type="invitation", target_id=invite.id)
    principal.db.commit()
    return {"status": "revoked"}


@router.post("/members/{user_id}/deactivate")
def deactivate_member(
    user_id: int,
    request: Request,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
) -> dict:
    _require_csrf(request, principal)
    _require_owner(principal)
    if user_id == principal.user.id:
        raise HTTPException(status_code=409, detail="The owner cannot deactivate their own account.")
    membership = principal.db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == principal.workspace.id,
            WorkspaceMembership.user_id == user_id,
        )
    )
    user = principal.db.get(WorkspaceUser, user_id)
    if membership is None or user is None:
        raise HTTPException(status_code=404, detail="Workspace member not found.")
    if membership.role == "owner":
        raise HTTPException(status_code=409, detail="Transfer workspace ownership before deactivating the owner.")
    user.is_active = False
    membership.status = "suspended"
    principal.db.query(WorkspaceSession).filter(
        WorkspaceSession.user_id == user.id,
        WorkspaceSession.workspace_id == principal.workspace.id,
        WorkspaceSession.revoked_at.is_(None),
    ).update({WorkspaceSession.revoked_at: _now()}, synchronize_session=False)
    _audit(principal.db, principal.workspace.id, "member.deactivated", actor_user_id=principal.user.id, target_type="user", target_id=user.id)
    principal.db.commit()
    return {"status": "deactivated", "user_id": user.id}
