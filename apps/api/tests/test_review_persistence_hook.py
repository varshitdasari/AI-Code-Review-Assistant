from types import SimpleNamespace

from app.config import settings
from app.schemas.review import ReviewFinding as CandidateFinding
from app.services.static_prefilter import ReviewFileContext


def test_persistence_failure_does_not_block_github_comments(monkeypatch):
    import app.services.review_persistence as persistence
    import app.services.review_service as review_service

    posted = []
    candidate = CandidateFinding(
        finding_id="candidate-1",
        category="security",
        rule_id="TEST_SECRET",
        title="Test finding",
        severity="high",
        confidence=0.95,
        file_path="src/app.py",
        line_number=2,
        evidence="password=[REDACTED]",
        description="A safe test finding.",
        suggested_fix=None,
        origin="static",
    )
    context = ReviewFileContext(
        path="src/app.py",
        language="python",
        source="safe line\\npassword = '[REDACTED]'\\n",
        added_line_numbers=frozenset({2}),
    )

    class FakeSession:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def rollback(self):
            return None

    monkeypatch.setattr(settings, "review_llm_provider", "disabled")
    monkeypatch.setattr(review_service, "get_installation_token", lambda installation_id: "test-token")
    monkeypatch.setattr(review_service, "get_pull_files", lambda *args: [])
    monkeypatch.setattr(review_service, "_post_phase1_marker_if_present", lambda **kwargs: 0)
    monkeypatch.setattr(review_service, "_load_review_files", lambda *args: ([context], []))
    monkeypatch.setattr(review_service, "filter_false_positives", lambda *args, **kwargs: [candidate])
    monkeypatch.setattr(review_service, "post_inline_comment", lambda **kwargs: (
        posted.append(kwargs) or {"html_url": "https://github.com/owner/repo/pull/4#discussion_r4"}
    ))
    monkeypatch.setattr(review_service, "upsert_pr_summary_comment", lambda **kwargs: None)
    monkeypatch.setattr(review_service, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(
        persistence,
        "save_review_run",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("database unavailable")),
    )

    result = review_service.review_pull_request({
        "installation": {"id": 10},
        "repository": {"full_name": "owner/repo"},
        "pull_request": {
            "number": 4,
            "title": "Test PR",
            "user": {"login": "author"},
            "base": {"ref": "main"},
            "head": {"ref": "feature", "sha": "a" * 40},
        },
    })

    assert result == 1
    assert len(posted) == 1


def test_unreviewable_pull_request_is_still_recorded_without_changing_comments(monkeypatch):
    import app.services.review_persistence as persistence
    import app.services.review_service as review_service

    saved = {}

    class FakeSession:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def commit(self):
            return None
        def rollback(self):
            return None

    monkeypatch.setattr(settings, "review_llm_provider", "disabled")
    monkeypatch.setattr(review_service, "get_installation_token", lambda installation_id: "test-token")
    monkeypatch.setattr(review_service, "get_pull_files", lambda *args: [])
    monkeypatch.setattr(review_service, "_post_phase1_marker_if_present", lambda **kwargs: 0)
    monkeypatch.setattr(review_service, "_load_review_files", lambda *args: ([], []))
    monkeypatch.setattr(review_service, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(
        persistence,
        "save_review_run",
        lambda session, data: saved.update(data) or SimpleNamespace(id=19),
    )
    monkeypatch.setattr(
        persistence,
        "save_findings",
        lambda session, review_id, findings, publication_results=None: saved.update({
            "review_id": review_id,
            "finding_count": len(findings),
        }) or 0,
    )

    result = review_service.review_pull_request({
        "installation": {"id": 10},
        "repository": {"full_name": "owner/repo"},
        "pull_request": {
            "number": 5,
            "title": "Documentation-only change",
            "user": {"login": "author"},
            "base": {"ref": "main"},
            "head": {"ref": "docs", "sha": "b" * 40},
        },
    })

    assert result == 0
    assert saved["files_reviewed"] == 0
    assert saved["review_id"] == 19
    assert saved["finding_count"] == 0
