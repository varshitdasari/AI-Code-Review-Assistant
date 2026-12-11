"""Cryptographic primitives for Phase 6 workspace accounts.

This module deliberately contains no HTTP or database access so its behavior can
be unit-tested independently of PostgreSQL, Redis and GitHub.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)


def hash_password(password: str) -> str:
    if len(password) < 12 or len(password) > 128:
        raise ValueError("Password must be between 12 and 128 characters.")
    if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        raise ValueError("Password must contain at least one letter and one number.")
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _encryption_key() -> bytes:
    encoded = settings.workspace_encryption_key.strip()
    if not encoded:
        raise RuntimeError("WORKSPACE_ENCRYPTION_KEY is not configured.")
    try:
        key = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    except Exception as exc:
        raise RuntimeError("WORKSPACE_ENCRYPTION_KEY must be URL-safe base64.") from exc
    if len(key) != 32:
        raise RuntimeError("WORKSPACE_ENCRYPTION_KEY must decode to exactly 32 bytes.")
    return key


def encrypt_totp_secret(secret: str) -> str:
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(_encryption_key()).encrypt(nonce, secret.encode("utf-8"), b"workspace-totp-v1")
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_totp_secret(encrypted: str) -> str:
    raw = base64.urlsafe_b64decode(encrypted.encode("ascii"))
    if len(raw) < 29:
        raise ValueError("Encrypted TOTP secret is invalid.")
    return AESGCM(_encryption_key()).decrypt(raw[:12], raw[12:], b"workspace-totp-v1").decode("utf-8")


def create_totp_secret() -> str:
    # RFC 4226/6238: a 160-bit shared secret encoded as unpadded Base32.
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def make_totp_uri(secret: str, username: str, issuer: str = "AI Code Review Assistant") -> str:
    label = f"{issuer}:{username}"
    query = urlencode({
        "secret": secret,
        "issuer": issuer,
        "algorithm": "SHA1",
        "digits": "6",
        "period": "30",
    })
    return f"otpauth://totp/{quote(label, safe='')}?{query}"


def _totp_at(secret: str, timestamp: float) -> str:
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded.upper(), casefold=True)
    counter = int(timestamp // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % 1_000_000:06d}"


def verify_totp(secret: str, code: str, *, at: datetime | None = None) -> bool:
    normalized = code.strip()
    if len(normalized) != 6 or not normalized.isascii() or not normalized.isdigit():
        return False
    try:
        timestamp = (at or datetime.now(timezone.utc)).timestamp()
        # Permit a single 30-second step of clock skew in either direction.
        return any(
            hmac.compare_digest(_totp_at(secret, timestamp + (step * 30)), normalized)
            for step in (-1, 0, 1)
        )
    except (ValueError, TypeError):
        return False


def create_recovery_codes(count: int = 10) -> list[str]:
    if count < 1 or count > 20:
        raise ValueError("Recovery-code count must be between 1 and 20.")
    return [secrets.token_hex(16).upper() for _ in range(count)]


def session_expiry(*, now: datetime | None = None) -> datetime:
    created = now or datetime.now(timezone.utc)
    return created + timedelta(minutes=max(15, min(settings.workspace_session_minutes, 10080)))


def matched_totp_step(
    secret: str,
    code: str,
    *,
    at: datetime | None = None,
    last_used_step: int | None = None,
) -> int | None:
    """Return the matching TOTP counter, rejecting a previously used counter."""
    normalized = code.strip()
    if len(normalized) != 6 or not normalized.isascii() or not normalized.isdigit():
        return None
    try:
        timestamp = (at or datetime.now(timezone.utc)).timestamp()
        current_step = int(timestamp // 30)
        for step in (current_step - 1, current_step, current_step + 1):
            if last_used_step is not None and step <= last_used_step:
                continue
            candidate = _totp_at(secret, step * 30)
            if hmac.compare_digest(candidate, normalized):
                return step
    except (ValueError, TypeError):
        return None
    return None


def create_workspace_auth_ticket(
    user_id: int,
    workspace_id: int,
    *,
    purpose: str,
    lifetime_seconds: int = 300,
    now: int | None = None,
) -> str:
    """Create a short-lived token usable only for MFA setup or verification."""
    import jwt
    import time

    secret = settings.workspace_auth_secret
    if len(secret) < 32:
        raise RuntimeError("WORKSPACE_AUTH_SECRET must contain at least 32 characters.")
    if purpose not in {"mfa_setup", "mfa_login"}:
        raise ValueError("Invalid workspace authentication ticket purpose.")
    issued = int(now if now is not None else time.time())
    return jwt.encode(
        {
            "iss": "ai-code-review-assistant-workspace",
            "purpose": purpose,
            "sub": str(user_id),
            "workspace_id": int(workspace_id),
            "iat": issued,
            "exp": issued + max(60, min(lifetime_seconds, 600)),
        },
        secret,
        algorithm="HS256",
    )


def read_workspace_auth_ticket(token: str, *, now: int | None = None) -> dict | None:
    import jwt
    import time

    secret = settings.workspace_auth_secret
    if len(secret) < 32:
        return None
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer="ai-code-review-assistant-workspace",
            options={"require": ["iss", "purpose", "sub", "workspace_id", "iat", "exp"]},
            leeway=0,
        )
    except jwt.PyJWTError:
        return None
    if claims.get("purpose") not in {"mfa_setup", "mfa_login"}:
        return None
    try:
        user_id = int(claims["sub"])
        workspace_id = int(claims["workspace_id"])
    except (TypeError, ValueError):
        return None
    if user_id <= 0 or workspace_id <= 0:
        return None
    if now is not None and int(now) >= int(claims["exp"]):
        return None
    return {
        "user_id": user_id,
        "workspace_id": workspace_id,
        "purpose": claims["purpose"],
        "expires_at": int(claims["exp"]),
    }
