from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1 import auth, ci
from app.config import settings
from app.database.models import PRReview, ReviewFinding
from app.schemas.ci import CIReviewRequest


def make_request(cookie: str | None = None) -> object:
    headers = []
    if cookie:
        headers.append((b"cookie", cookie.encode("latin1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    from starlette.requests import Request
    return Request(scope)


def sqlite_session_factory(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    PRReview.__table__.create(engine)
    ReviewFinding.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(ci, "SessionLocal", factory)
    return engine, factory


def test_oauth_state_cookie_is_signed_and_must_match(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    token = auth.create_oauth_state_token("random-state")

    assert auth.validate_oauth_state("random-state", token) is True
    assert auth.validate_oauth_state("different-state", token) is False
    assert auth.validate_oauth_state("random-state", "not-a-jwt") is False


def test_session_token_contains_only_dashboard_identity(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    token = auth.create_session_token({
        "login": "reviewer",
        "name": "Review User",
        "avatar_url": "https://avatars.githubusercontent.com/u/1",
    })

    claims = auth.read_session_token(token)
    assert claims == {
        "login": "reviewer",
        "name": "Review User",
        "avatar_url": "https://avatars.githubusercontent.com/u/1",
    }
    assert auth.read_session_token("broken") is None


def test_dashboard_requires_session_in_production_even_with_api_key(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "api_access_token", "dev-key")

    with pytest.raises(HTTPException) as error:
        auth.get_dashboard_user(make_request(), x_api_key="dev-key")
    assert error.value.status_code == 401


def test_dashboard_accepts_api_key_only_in_development(monkeypatch):
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "api_access_token", "dev-key")

    user = auth.get_dashboard_user(make_request(), x_api_key="dev-key")
    assert user["login"] == "local-development"


def test_dashboard_accepts_signed_session_cookie(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    token = auth.create_session_token({"login": "reviewer", "name": "Reviewer"})

    user = auth.get_dashboard_user(make_request(f"{auth.SESSION_COOKIE}={token}"))
    assert user["login"] == "reviewer"


def test_github_login_sets_http_only_lax_state_cookie(monkeypatch):
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    monkeypatch.setattr(settings, "github_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "github_oauth_client_secret", "client-secret")
    monkeypatch.setattr(settings, "github_oauth_redirect_uri", "http://localhost:8000/api/v1/auth/github/callback")
    monkeypatch.setattr(settings, "dashboard_allowed_github_users", "reviewer")
    monkeypatch.setattr(settings, "dashboard_allowed_github_orgs", "")

    response = auth.github_login(make_request())
    cookie = response.headers["set-cookie"].lower()
    assert response.status_code == 302
    assert "github.com/login/oauth/authorize" in response.headers["location"]
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie


def test_github_callback_rejects_invalid_oauth_state(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    request = make_request(f"{auth.STATE_COOKIE}=invalid")

    with pytest.raises(HTTPException) as error:
        asyncio.run(auth.github_callback(request, code="oauth-code", state="wrong"))
    assert error.value.status_code == 400


def test_github_callback_creates_secure_session_cookie_and_checks_allowlist(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    monkeypatch.setattr(settings, "dashboard_allowed_github_users", "reviewer")
    monkeypatch.setattr(settings, "dashboard_allowed_github_orgs", "")
    monkeypatch.setattr(settings, "dashboard_url", "https://review.example.com")
    state_value = "csrf-state"
    state_token = auth.create_oauth_state_token(state_value)

    async def fake_exchange(_code):
        return {"login": "reviewer", "name": "Reviewer", "avatar_url": None}, set()

    monkeypatch.setattr(auth, "_exchange_code_for_identity", fake_exchange)
    response = asyncio.run(auth.github_callback(
        make_request(f"{auth.STATE_COOKIE}={state_token}"),
        code="oauth-code",
        state=state_value,
    ))
    cookie = response.headers.getlist("set-cookie")
    combined = "\n".join(cookie).lower()
    assert response.status_code == 303
    assert response.headers["location"] == "https://review.example.com/"
    assert auth.SESSION_COOKIE in combined
    assert "httponly" in combined
    assert "secure" in combined
    assert "samesite=lax" in combined


def test_github_callback_denies_user_not_in_allowlist(monkeypatch):
    monkeypatch.setattr(settings, "dashboard_session_secret", "s" * 48)
    monkeypatch.setattr(settings, "dashboard_allowed_github_users", "allowed-user")
    monkeypatch.setattr(settings, "dashboard_allowed_github_orgs", "")
    state_value = "csrf-state"
    state_token = auth.create_oauth_state_token(state_value)

    async def fake_exchange(_code):
        return {"login": "someone-else", "name": "Someone"}, set()

    monkeypatch.setattr(auth, "_exchange_code_for_identity", fake_exchange)
    with pytest.raises(HTTPException) as error:
        asyncio.run(auth.github_callback(
            make_request(f"{auth.STATE_COOKIE}={state_token}"),
            code="oauth-code",
            state=state_value,
        ))
    assert error.value.status_code == 403


def test_ci_secret_uses_bearer_and_constant_time_comparison(monkeypatch):
    monkeypatch.setattr(settings, "ci_trigger_secret", "ci-secret")
    ci.require_ci_secret("Bearer ci-secret")
    with pytest.raises(HTTPException) as error:
        ci.require_ci_secret("Bearer wrong-secret")
    assert error.value.status_code == 401


def test_ci_request_validates_owner_repo_number_and_full_sha():
    valid = CIReviewRequest(
        repository="owner/repo",
        pull_number=42,
        head_sha="A" * 40,
    )
    assert valid.head_sha == "a" * 40
    with pytest.raises(ValueError):
        CIReviewRequest(repository="owner/../repo", pull_number=42, head_sha="a" * 40)
    with pytest.raises(ValueError):
        CIReviewRequest(repository="owner/repo", pull_number=0, head_sha="a" * 40)
    with pytest.raises(ValueError):
        CIReviewRequest(repository="owner/repo", pull_number=42, head_sha="short")


def test_ci_preflight_rejects_sha_mismatch(monkeypatch):
    monkeypatch.setattr(ci, "create_app_jwt", lambda: "app-jwt")
    monkeypatch.setattr(ci, "get_installation_token", lambda installation_id: "installation-token")
    responses = [
        SimpleNamespace(status_code=200, json=lambda: {"id": 77}, raise_for_status=lambda: None),
        SimpleNamespace(
            status_code=200,
            json=lambda: {
                "state": "open",
                "head": {"sha": "b" * 40, "ref": "feature", "repo": {"full_name": "owner/repo"}},
                "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
                "user": {"login": "contributor"},
            },
            raise_for_status=lambda: None,
        ),
    ]
    monkeypatch.setattr(ci.httpx, "get", lambda *args, **kwargs: responses.pop(0))

    with pytest.raises(HTTPException) as error:
        ci.validate_github_pull_request("owner/repo", 12, "a" * 40)
    assert error.value.status_code == 409
    assert "SHA" in error.value.detail


def test_ci_preflight_rejects_repository_without_app_installation(monkeypatch):
    monkeypatch.setattr(ci, "create_app_jwt", lambda: "app-jwt")
    missing = SimpleNamespace(status_code=404, json=lambda: {}, raise_for_status=lambda: None)
    monkeypatch.setattr(ci.httpx, "get", lambda *args, **kwargs: missing)

    with pytest.raises(HTTPException) as error:
        ci.validate_github_pull_request("owner/repo", 12, "a" * 40)
    assert error.value.status_code == 403


def test_ci_review_creation_is_idempotent_for_repo_pr_sha(monkeypatch):
    engine, factory = sqlite_session_factory(monkeypatch)
    try:
        request_data = CIReviewRequest(repository="owner/repo", pull_number=12, head_sha="a" * 40)
        pr_data = {
            "title": "Improve auth",
            "user": {"login": "contributor"},
            "base": {"ref": "main"},
            "head": {"ref": "feature"},
            "changed_files": 3,
        }
        first, duplicate_first = ci._create_or_get_review(request_data, pr_data)
        second, duplicate_second = ci._create_or_get_review(request_data, pr_data)
        assert first.id == second.id
        assert duplicate_first is False
        assert duplicate_second is True
        with factory() as session:
            assert session.query(PRReview).count() == 1
    finally:
        engine.dispose()


def test_ci_status_reports_persisted_severity_counts(monkeypatch):
    engine, factory = sqlite_session_factory(monkeypatch)
    try:
        with factory() as session:
            review = PRReview(
                repository="owner/repo", pr_number=12, head_sha="a" * 40,
                trigger_source="ci", status="processed",
                started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc),
                files_reviewed=3, comments_posted=1,
            )
            session.add(review)
            session.flush()
            session.add(ReviewFinding(
                review_id=review.id, category="security", rule_id="SQL_INJECTION",
                title="SQL injection", severity="high", confidence=0.9,
                file_path="app.py", line_number=12,
            ))
            review_id = review.id
            session.commit()
        result = ci.get_ci_review_status(make_request(), review_id)
        assert result.review_id == review_id
        assert result.status == "processed"
        assert result.findings_by_severity == {"high": 1}
    finally:
        engine.dispose()


def test_ci_rate_limiter_blocks_excess_requests():
    ci._rate_windows.clear()
    request = make_request()
    ci._rate_limit(request, "ci-test", limit=1)
    with pytest.raises(HTTPException) as error:
        ci._rate_limit(request, "ci-test", limit=1)
    assert error.value.status_code == 429



def test_github_login_denies_when_allowlist_is_empty(monkeypatch):
    monkeypatch.setattr(settings, "github_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "github_oauth_client_secret", "client-secret")
    monkeypatch.setattr(settings, "dashboard_allowed_github_users", "")
    monkeypatch.setattr(settings, "dashboard_allowed_github_orgs", "")
    with pytest.raises(HTTPException) as error:
        auth.github_login(make_request())
    assert error.value.status_code == 403


def test_logout_clears_session_and_state_cookies(monkeypatch):
    from starlette.responses import Response
    monkeypatch.setattr(settings, "environment", "production")
    response = Response()
    result = auth.logout(make_request(), response)
    cookies = "\n".join(response.headers.getlist("set-cookie")).lower()
    assert result["status"] == "signed_out"
    assert auth.SESSION_COOKIE in cookies
    assert auth.STATE_COOKIE in cookies
    assert "max-age=0" in cookies
    assert "httponly" in cookies
    assert "secure" in cookies


def test_ci_preflight_rejects_fork_by_default(monkeypatch):
    monkeypatch.setattr(ci, "create_app_jwt", lambda: "app-jwt")
    monkeypatch.setattr(ci, "get_installation_token", lambda installation_id: "installation-token")
    monkeypatch.setattr(settings, "ci_allow_forks", False)
    responses = [
        SimpleNamespace(status_code=200, json=lambda: {"id": 77}, raise_for_status=lambda: None),
        SimpleNamespace(
            status_code=200,
            json=lambda: {
                "state": "open",
                "head": {"sha": "a" * 40, "ref": "feature", "repo": {"full_name": "contributor/repo"}},
                "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
                "user": {"login": "contributor"},
            },
            raise_for_status=lambda: None,
        ),
    ]
    monkeypatch.setattr(ci.httpx, "get", lambda *args, **kwargs: responses.pop(0))
    with pytest.raises(HTTPException) as error:
        ci.validate_github_pull_request("owner/repo", 12, "a" * 40)
    assert error.value.status_code == 403
    assert "Fork" in error.value.detail


def test_ci_trigger_returns_accepted_and_reuses_existing_review(monkeypatch):
    from fastapi import BackgroundTasks

    engine, _factory = sqlite_session_factory(monkeypatch)
    try:
        request_data = CIReviewRequest(repository="owner/repo", pull_number=12, head_sha="a" * 40)
        pr_data = {
            "title": "Improve auth",
            "user": {"login": "contributor"},
            "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
            "head": {"ref": "feature", "repo": {"full_name": "owner/repo"}, "sha": "a" * 40},
            "changed_files": 2,
        }
        monkeypatch.setattr(ci, "validate_github_pull_request", lambda *args: (77, pr_data))
        first_tasks = BackgroundTasks()
        first = ci.trigger_ci_review(make_request(), request_data, first_tasks)
        second_tasks = BackgroundTasks()
        second = ci.trigger_ci_review(make_request(), request_data, second_tasks)
        assert first.review_id == second.review_id
        assert first.duplicate is False
        assert second.duplicate is True
        assert len(first_tasks.tasks) == 1
        assert len(second_tasks.tasks) == 0
    finally:
        engine.dispose()



def test_every_dashboard_route_has_session_dependency():
    from app.api.v1.dashboard import router as dashboard_router
    from app.api.v1.workspace_auth import get_workspace_principal

    for route in dashboard_router.routes:
        if not getattr(route, "path", "").startswith("/api/v1/dashboard/"):
            continue
        dependency_calls = {dependency.call for dependency in route.dependant.dependencies}
        assert get_workspace_principal in dependency_calls, route.path