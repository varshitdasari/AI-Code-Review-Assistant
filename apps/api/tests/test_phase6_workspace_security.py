from __future__ import annotations

import base64
import secrets
from datetime import datetime, timezone

import pytest

from app.config import settings
from app.services import workspace_security as security


def test_password_hash_is_not_plaintext_and_verifies():
    password = "StrongPassphrase2026!"
    password_hash = security.hash_password(password)

    assert password_hash != password
    assert password_hash.startswith("$argon2id$")
    assert security.verify_password(password, password_hash) is True
    assert security.verify_password("incorrect", password_hash) is False


@pytest.mark.parametrize("password", ["short1A", "allletterswithoutdigits", "123456789012"])
def test_password_policy_rejects_weak_passwords(password):
    with pytest.raises(ValueError):
        security.hash_password(password)


def test_opaque_token_hash_is_stable_but_does_not_reveal_token():
    token = security.new_opaque_token()
    digest = security.hash_token(token)

    assert len(token) >= 48
    assert len(digest) == 64
    assert digest != token
    assert security.hash_token(token) == digest
    assert security.hash_token(security.new_opaque_token()) != digest


def test_totp_secret_is_encrypted_and_round_trips(monkeypatch):
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setattr(settings, "workspace_encryption_key", key)
    secret = security.create_totp_secret()

    encrypted = security.encrypt_totp_secret(secret)
    assert encrypted != secret
    assert security.decrypt_totp_secret(encrypted) == secret


def test_totp_secret_requires_exact_32_byte_encryption_key(monkeypatch):
    monkeypatch.setattr(settings, "workspace_encryption_key", "not-a-valid-key")
    with pytest.raises(RuntimeError):
        security.encrypt_totp_secret("JBSWY3DPEHPK3PXP")


def test_totp_verification_accepts_current_code_and_rejects_invalid_code():
    secret = security.create_totp_secret()
    now = datetime.now(timezone.utc)
    code = security._totp_at(secret, now.timestamp())

    assert security.verify_totp(secret, code, at=now) is True
    assert security.verify_totp(secret, "123", at=now) is False
    assert security.verify_totp(secret, "abcdef", at=now) is False
    assert security.verify_totp(secret, "123 456", at=now) is False


def test_recovery_codes_are_unique_and_bounded():
    codes = security.create_recovery_codes(10)

    assert len(codes) == 10
    assert len(set(codes)) == 10
    assert all(len(code) == 32 for code in codes)
    with pytest.raises(ValueError):
        security.create_recovery_codes(0)


def test_session_expiry_respects_configured_limit(monkeypatch):
    monkeypatch.setattr(settings, "workspace_session_minutes", 60)
    now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)

    assert security.session_expiry(now=now) == datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)
