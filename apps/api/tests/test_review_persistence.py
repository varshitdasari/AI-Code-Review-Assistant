from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.models import PRReview, ReviewFinding
from app.services.review_persistence import redact_text, save_findings, save_review_run


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    PRReview.__table__.create(engine)
    ReviewFinding.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as value:
        yield value
    engine.dispose()


def sample_review(**overrides):
    value = {
        "repository": "owner/repo",
        "pr_number": 17,
        "pr_title": "Add account lookup",
        "author": "contributor",
        "base_ref": "main",
        "head_ref": "feature/account",
        "head_sha": "a" * 40,
        "trigger_source": "webhook",
        "status": "processed",
        "started_at": datetime.now(timezone.utc),
        "finished_at": datetime.now(timezone.utc),
        "files_reviewed": 3,
        "comments_posted": 1,
        "summary": "Checks account input and handles errors.",
        "delivery_id": None,
    }
    value.update(overrides)
    return value


def sample_finding(**overrides):
    value = {
        "finding_id": "finding-1",
        "category": "security",
        "rule_id": "SQL_INJECTION",
        "title": "Potential SQL injection",
        "severity": "high",
        "confidence": 0.91,
        "file_path": "app/db.py",
        "line_number": 42,
        "evidence": 'cursor.execute("SELECT * FROM account WHERE id = " + user_id)',
        "description": "User input is concatenated into a SQL statement.",
    }
    value.update(overrides)
    return value


def test_save_review_and_findings_round_trip(session):
    review = save_review_run(session, sample_review())
    inserted = save_findings(
        session,
        review.id,
        [sample_finding()],
        publication_results={"finding-1": {"published": True, "url": "https://github.com/owner/repo/pull/17#discussion_r1"}},
    )
    session.commit()

    loaded = session.get(PRReview, review.id)
    findings = session.query(ReviewFinding).filter_by(review_id=review.id).all()
    assert loaded is not None
    assert loaded.repository == "owner/repo"
    assert loaded.pr_number == 17
    assert loaded.files_reviewed == 3
    assert inserted == 1
    assert len(findings) == 1
    assert findings[0].rule_id == "SQL_INJECTION"
    assert findings[0].comment_published is True
    assert findings[0].github_comment_url.endswith("discussion_r1")


def test_save_review_is_idempotent_when_delivery_id_is_missing(session):
    first = save_review_run(session, sample_review())
    second = save_review_run(session, sample_review(comments_posted=2))
    session.commit()

    count = session.query(PRReview).count()
    assert first.id == second.id
    assert count == 1


def test_save_review_is_idempotent_for_same_delivery_key(session):
    payload = sample_review(delivery_id="delivery-abc")
    first = save_review_run(session, payload)
    second = save_review_run(session, payload)
    session.commit()
    assert first.id == second.id
    assert session.query(PRReview).count() == 1


def test_save_findings_deduplicates_replayed_findings(session):
    review = save_review_run(session, sample_review())
    first_count = save_findings(session, review.id, [sample_finding()])
    session.commit()
    second_count = save_findings(session, review.id, [sample_finding()])
    session.commit()

    assert first_count == 1
    assert second_count == 0
    assert session.query(ReviewFinding).count() == 1


def test_secret_redaction_covers_password_tokens_and_private_keys():
    source = (
        "password=superSecretValue "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.longtokenvalue "
        "-----BEGIN " + "RSA PRIVATE KEY" + "-----private-material-----END " + "RSA PRIVATE KEY" + "-----"
    )
    redacted = redact_text(source)
    assert redacted is not None
    assert "superSecretValue" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "private-material" not in redacted
    assert "[REDACTED" in redacted


def test_saved_finding_evidence_is_redacted_and_bounded(session):
    review = save_review_run(session, sample_review())
    long_secret = "A" * 48
    finding = sample_finding(evidence=f"password={long_secret}")
    save_findings(session, review.id, [finding])
    session.commit()

    saved = session.query(ReviewFinding).one()
    assert long_secret not in (saved.evidence or "")
    assert "[REDACTED]" in (saved.evidence or "")
    assert len(saved.evidence or "") <= 2000
