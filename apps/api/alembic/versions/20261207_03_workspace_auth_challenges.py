"""Add short-lived one-time MFA challenges for workspace login/setup."""
from alembic import op

revision = "20261207_03"
down_revision = "20261207_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_auth_challenges (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES workspace_users(id) ON DELETE CASCADE,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            purpose VARCHAR(20) NOT NULL,
            token_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ,
            CONSTRAINT uq_workspace_auth_challenges_token_hash UNIQUE (token_hash),
            CONSTRAINT ck_workspace_auth_challenges_purpose CHECK (purpose IN ('mfa_setup','mfa_login'))
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_auth_challenges_user_expires ON workspace_auth_challenges (user_id, expires_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS workspace_auth_challenges")
