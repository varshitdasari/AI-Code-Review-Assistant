"""Add PR review history and redacted finding persistence.

This is additive: it creates only pr_reviews and review_findings.
Revision ID: 20261207_01
Revises:
"""
from alembic import op

revision = "20261207_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # IF NOT EXISTS supports the existing local startup path, which uses
    # SQLAlchemy create_all(), without touching or recreating Phase 1-2 tables.
    op.execute("""
        CREATE TABLE IF NOT EXISTS pr_reviews (
            id SERIAL PRIMARY KEY,
            repository VARCHAR(255) NOT NULL,
            pr_number INTEGER NOT NULL,
            pr_title VARCHAR(1024),
            author VARCHAR(255),
            base_ref VARCHAR(255),
            head_ref VARCHAR(255),
            head_sha VARCHAR(64) NOT NULL,
            trigger_source VARCHAR(16) NOT NULL DEFAULT 'webhook',
            status VARCHAR(32) NOT NULL DEFAULT 'processed',
            started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            finished_at TIMESTAMPTZ,
            files_reviewed INTEGER NOT NULL DEFAULT 0,
            comments_posted INTEGER NOT NULL DEFAULT 0,
            summary TEXT,
            delivery_id VARCHAR(128),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_pr_reviews_repository_created_at
        ON pr_reviews (repository, created_at)
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_pr_reviews_delivery_key
        ON pr_reviews (repository, pr_number, head_sha, delivery_id)
        WHERE delivery_id IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_pr_reviews_without_delivery_key
        ON pr_reviews (repository, pr_number, head_sha)
        WHERE delivery_id IS NULL
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS review_findings (
            id SERIAL PRIMARY KEY,
            review_id INTEGER NOT NULL REFERENCES pr_reviews(id) ON DELETE CASCADE,
            category VARCHAR(32) NOT NULL,
            rule_id VARCHAR(128) NOT NULL,
            title VARCHAR(512) NOT NULL,
            severity VARCHAR(16) NOT NULL,
            confidence DOUBLE PRECISION NOT NULL DEFAULT 0,
            file_path VARCHAR(1024) NOT NULL,
            line_number INTEGER NOT NULL,
            evidence TEXT,
            description TEXT,
            comment_published BOOLEAN NOT NULL DEFAULT FALSE,
            github_comment_url VARCHAR(2048),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_review_findings_file_path
        ON review_findings (file_path)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_review_findings_review_id
        ON review_findings (review_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_review_findings_severity_created_at
        ON review_findings (severity, created_at)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS review_findings")
    op.execute("DROP TABLE IF EXISTS pr_reviews")
