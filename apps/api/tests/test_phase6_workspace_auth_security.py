from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

from app.config import settings
from app.services import workspace_security as security


def test_totp_match_returns_counter_and_rejects_replay():
    secret = security.create_totp_secret()
    now = datetime.now(timezone.utc)
    counter = int(now.timestamp() // 30)
    code = security._totp_at(secret, counter * 30)

    assert security.matched_totp_step(secret, code, at=now) == counter
    assert security.matched_totp_step(secret, code, at=now, last_used_step=counter) is None


def test_totp_match_rejects_malformed_codes():
    secret = security.create_totp_secret()
    assert security.matched_totp_step(secret, "12345") is None
    assert security.matched_totp_step(secret, "12345x") is None
    assert security.matched_totp_step(secret, "１２３４５６") is None


def test_workspace_auth_ticket_is_purpose_scoped_and_signed(monkeypatch):
    monkeypatch.setattr(settings, "workspace_auth_secret", "unit-test-only-secret-value-at-least-32-chars")
    ticket = security.create_workspace_auth_ticket(10, 20, purpose="mfa_setup", lifetime_seconds=600)

    assert security.read_workspace_auth_ticket(ticket) == {
        "user_id": 10,
        "workspace_id": 20,
        "purpose": "mfa_setup",
        "expires_at": security.read_workspace_auth_ticket(ticket)["expires_at"],
    }
    assert security.read_workspace_auth_ticket(ticket)["expires_at"] > int(time.time())
    assert security.read_workspace_auth_ticket(ticket + "tampered") is None


def test_workspace_auth_ticket_requires_separate_signing_secret(monkeypatch):
    monkeypatch.setattr(settings, "workspace_auth_secret", "too-short")
    with pytest.raises(RuntimeError):
        security.create_workspace_auth_ticket(1, 1, purpose="mfa_login")


def test_workspace_auth_ticket_rejects_unsupported_purpose(monkeypatch):
    monkeypatch.setattr(settings, "workspace_auth_secret", "unit-test-only-secret-value-at-least-32-chars")
    with pytest.raises(ValueError):
        security.create_workspace_auth_ticket(1, 1, purpose="session")
