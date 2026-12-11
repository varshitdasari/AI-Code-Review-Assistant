from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace

from sqlalchemy import Text, create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.v1 import dashboard
from app.database.models import (
    Base, CodeChunk, CodeFile, CodeImport, CodeReference, CodeSymbol,
    PRReview, Repository, ReviewFinding,
)



def owner_principal():
    # Direct-call unit tests bypass FastAPI dependency injection. Use the same
    # owner-level repository scope that the authenticated route applies.
    return SimpleNamespace(
        membership=SimpleNamespace(role="owner"),
        user=SimpleNamespace(id=1),
        workspace=SimpleNamespace(id=1),
    )


def make_session():
    engine = create_engine("sqlite:///:memory:")
    # The production database uses PostgreSQL TSVECTOR. Keep this unit-test
    # fixture portable to SQLite without changing the production schema.
    vector_type = CodeChunk.__table__.c.search_vector.type
    if "sqlite" not in vector_type._variant_mapping:
        CodeChunk.__table__.c.search_vector.type = vector_type.with_variant(Text(), "sqlite")
    tables = [
        Repository.__table__,
        CodeFile.__table__,
        CodeChunk.__table__,
        CodeSymbol.__table__,
        CodeImport.__table__,
        CodeReference.__table__,
        PRReview.__table__,
        ReviewFinding.__table__,
    ]
    for table in tables:
        table.create(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)()


def add_review(session, *, repository="owner/repo", number=1, title="Review PR",
               status="processed", head_sha=None, started_at=None):
    repo_row = session.scalar(select(Repository).where(Repository.full_name == repository))
    if repo_row is None:
        repo_id = int.from_bytes(sha256(repository.encode("utf-8")).digest()[:7], "big")
        session.add(Repository(github_repo_id=repo_id, full_name=repository, default_branch="main"))
        session.flush()
    review = PRReview(
        repository=repository,
        pr_number=number,
        pr_title=title,
        author="dev",
        base_ref="main",
        head_ref=f"feature-{number}",
        head_sha=head_sha or f"{number:040x}",
        trigger_source="webhook",
        status=status,
        started_at=started_at or datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
        files_reviewed=2,
        comments_posted=1,
        summary="Review completed.",
    )
    session.add(review)
    session.flush()
    return review


def add_finding(session, review, *, path="src/app.py", severity="high",
                category="security", rule="TEST_RULE", line=12, title="Test finding",
                created_at=None):
    finding = ReviewFinding(
        review_id=review.id,
        category=category,
        rule_id=rule,
        title=title,
        severity=severity,
        confidence=0.9,
        file_path=path,
        line_number=line,
        evidence="redacted evidence",
        description="A test finding.",
        comment_published=True,
        github_comment_url="https://github.com/owner/repo/pull/1#discussion_r1",
        created_at=created_at or datetime.now(timezone.utc),
    )
    session.add(finding)
    session.flush()
    return finding


def test_reviews_filter_by_search_severity_and_paginate():
    engine, session = make_session()
    try:
        review_a = add_review(session, number=1, title="Authentication validation")
        review_b = add_review(session, number=2, title="Cache cleanup")
        review_c = add_review(session, number=3, title="Authentication refresh")
        add_finding(session, review_a, severity="critical")
        add_finding(session, review_b, severity="low")
        add_finding(session, review_c, severity="critical")
        session.commit()

        result = dashboard.dashboard_reviews(
            q="Authentication",
            repository=None,
            status=None,
            severity="critical",
            date_from=None,
            date_to=None,
            limit=1,
            offset=0,
            principal=owner_principal(),
            session=session,
        )
        assert result.count == 2
        assert len(result.items) == 1
        assert result.items[0].pr_number in {1, 3}
        assert result.items[0].findings_count == 1
    finally:
        session.close()
        engine.dispose()


def test_review_detail_returns_redacted_findings_and_github_url():
    engine, session = make_session()
    try:
        review = add_review(session)
        add_finding(session, review, severity="critical", line=7)
        session.commit()

        result = dashboard.dashboard_review_detail(review.id, principal=owner_principal(), session=session)
        assert result.pr_number == 1
        assert len(result.findings) == 1
        assert result.findings[0].severity == "critical"
        assert result.findings[0].line_number == 7
        assert result.findings[0].github_comment_url.endswith("discussion_r1")
    finally:
        session.close()
        engine.dispose()


def test_hotspots_use_weighted_severity_and_latest_finding_tie_breaker():
    engine, session = make_session()
    try:
        review = add_review(session)
        # Two high findings => score 6; one critical => 5; four low => 4.
        add_finding(session, review, path="src/high.py", severity="high", line=1)
        add_finding(session, review, path="src/high.py", severity="high", line=2)
        add_finding(session, review, path="src/critical.py", severity="critical", line=3)
        for line in range(4):
            add_finding(session, review, path="src/low.py", severity="low", line=10 + line)
        session.commit()

        result = dashboard.dashboard_hotspots(repository=None, date_from=None, date_to=None, limit=50, offset=0, principal=owner_principal(), session=session)
        assert result.available is True
        assert [item.file_path for item in result.items] == [
            "src/high.py", "src/critical.py", "src/low.py"
        ]
        assert result.items[0].weighted_score == 6
        assert result.items[1].critical_count == 1
        assert "critical=5" in result.message
    finally:
        session.close()
        engine.dispose()


def test_hotspots_apply_repository_and_date_filters():
    engine, session = make_session()
    try:
        old_review = add_review(
            session,
            repository="owner/old",
            number=8,
            started_at=datetime.now(timezone.utc) - timedelta(days=90),
        )
        new_review = add_review(session, repository="owner/current", number=9)
        add_finding(session, old_review, path="old.py", severity="critical",
                    created_at=datetime.now(timezone.utc) - timedelta(days=90))
        add_finding(session, new_review, path="new.py", severity="high")
        session.commit()

        result = dashboard.dashboard_hotspots(
            repository="owner/current",
            date_from=datetime.now(timezone.utc).date() - timedelta(days=2),
            date_to=None,
            limit=50,
            offset=0,
            principal=owner_principal(),
            session=session,
        )
        assert result.count == 1
        assert result.items[0].file_path == "new.py"
    finally:
        session.close()
        engine.dispose()


def test_overview_aggregates_review_and_finding_metrics():
    engine, session = make_session()
    try:
        review = add_review(session, status="processed")
        failed = add_review(session, number=2, status="failed")
        add_finding(session, review, severity="critical", category="security")
        add_finding(session, review, severity="high", category="quality", path="src/other.py")
        session.commit()

        result = dashboard.dashboard_overview(principal=owner_principal(), session=session)
        assert result.metrics.total_reviews == 2
        assert result.metrics.successful_reviews == 1
        assert result.metrics.failed_reviews == 1
        assert result.metrics.total_findings == 2
        assert result.metrics.critical_findings == 1
        assert result.metrics.high_findings == 1
        assert {item.category for item in result.findings_by_category} == {"security", "quality"}
        assert len(result.activity_over_time) == 14
        assert result.recent_activity[0].id in {review.id, failed.id}
    finally:
        session.close()
        engine.dispose()


def test_repository_response_contains_all_index_counts():
    engine, session = make_session()
    try:
        repository = Repository(
            github_repo_id=123,
            full_name="owner/repo",
            default_branch="main",
            last_indexed_sha="a" * 40,
        )
        session.add(repository)
        session.flush()
        code_file = CodeFile(
            repository_id=repository.id,
            path="src/app.py",
            language="python",
            size_bytes=128,
            indexed_commit_sha="a" * 40,
        )
        session.add(code_file)
        session.flush()
        symbol = CodeSymbol(
            code_file_id=code_file.id,
            name="main",
            qualified_name="app.main",
            symbol_type="function",
            signature="def main()",
            start_line=1,
            end_line=3,
        )
        session.add(symbol)
        session.flush()
        session.add(CodeImport(
            code_file_id=code_file.id, module="os", imported_name=None,
            alias=None, line=1,
        ))
        session.add(CodeReference(
            code_file_id=code_file.id, source_symbol_id=symbol.id,
            target_symbol_id=None, target_name="run", reference_type="call", line=2,
        ))
        session.commit()

        result = dashboard.dashboard_repositories(principal=owner_principal(), session=session)
        assert result.count == 1
        item = result.items[0]
        assert item.indexed_file_count == 1
        assert item.chunk_count == 0
        assert item.symbol_count == 1
        assert item.import_count == 1
        assert item.reference_count == 1
    finally:
        session.close()
        engine.dispose()
