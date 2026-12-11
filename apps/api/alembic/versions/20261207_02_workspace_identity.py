"""Add private workspace identity, session, invitation and audit tables.

Revision ID: 20261207_02
Revises: 20261207_01
This migration is additive and idempotent because the local app startup path
may create tables from Base.metadata before Alembic records this revision.
"""
from alembic import op

revision = "20261207_02"
down_revision = "20261207_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # IF NOT EXISTS is required for compatibility with initialize_database(),
    # which calls Base.metadata.create_all() during API startup.
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspaces (
            id SERIAL PRIMARY KEY,
            name VARCHAR(160) NOT NULL,
            slug VARCHAR(80) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_workspaces_slug UNIQUE (slug)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_users (
            id SERIAL PRIMARY KEY,
            username VARCHAR(64) NOT NULL,
            email VARCHAR(320) NOT NULL,
            display_name VARCHAR(120) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE,
            mfa_secret_encrypted TEXT,
            mfa_pending_secret_encrypted TEXT,
            mfa_last_used_step INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_login_at TIMESTAMPTZ,
            CONSTRAINT uq_workspace_users_username UNIQUE (username),
            CONSTRAINT uq_workspace_users_email UNIQUE (email)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_memberships (
            id SERIAL PRIMARY KEY,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES workspace_users(id) ON DELETE CASCADE,
            role VARCHAR(32) NOT NULL DEFAULT 'viewer',
            status VARCHAR(20) NOT NULL DEFAULT 'active',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_workspace_membership_workspace_user UNIQUE (workspace_id, user_id),
            CONSTRAINT ck_workspace_memberships_role CHECK (role IN ('owner','workspace_admin','reviewer','viewer')),
            CONSTRAINT ck_workspace_memberships_status CHECK (status IN ('active','suspended'))
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_sessions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES workspace_users(id) ON DELETE CASCADE,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            token_hash VARCHAR(64) NOT NULL,
            csrf_token_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMPTZ NOT NULL,
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            revoked_at TIMESTAMPTZ,
            user_agent VARCHAR(512),
            CONSTRAINT uq_workspace_sessions_token_hash UNIQUE (token_hash)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_invitations (
            id SERIAL PRIMARY KEY,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            invited_by_user_id INTEGER NOT NULL REFERENCES workspace_users(id) ON DELETE RESTRICT,
            email VARCHAR(320) NOT NULL,
            role VARCHAR(32) NOT NULL DEFAULT 'viewer',
            token_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMPTZ NOT NULL,
            accepted_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            CONSTRAINT uq_workspace_invitations_token_hash UNIQUE (token_hash),
            CONSTRAINT ck_workspace_invitations_role CHECK (role IN ('workspace_admin','reviewer','viewer'))
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_recovery_codes (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES workspace_users(id) ON DELETE CASCADE,
            code_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            used_at TIMESTAMPTZ,
            CONSTRAINT uq_workspace_recovery_codes_hash UNIQUE (code_hash)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_repository_permissions (
            id SERIAL PRIMARY KEY,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            repository_id INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES workspace_users(id) ON DELETE CASCADE,
            access_level VARCHAR(16) NOT NULL DEFAULT 'read',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_workspace_repo_permission UNIQUE (workspace_id, repository_id, user_id),
            CONSTRAINT ck_workspace_repo_permission_level CHECK (access_level IN ('read','write','admin'))
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS workspace_audit_logs (
            id SERIAL PRIMARY KEY,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            actor_user_id INTEGER REFERENCES workspace_users(id) ON DELETE SET NULL,
            action VARCHAR(80) NOT NULL,
            target_type VARCHAR(60),
            target_id VARCHAR(100),
            details TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_memberships_user_status ON workspace_memberships (user_id, status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_memberships_workspace_role ON workspace_memberships (workspace_id, role)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_workspace_one_owner ON workspace_memberships (workspace_id) WHERE role = 'owner'")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_sessions_user_expires ON workspace_sessions (user_id, expires_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_invitations_workspace_email ON workspace_invitations (workspace_id, email)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_recovery_codes_user_used ON workspace_recovery_codes (user_id, used_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_repo_permissions_user ON workspace_repository_permissions (workspace_id, user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_audit_logs_workspace_created ON workspace_audit_logs (workspace_id, created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_workspace_audit_logs_actor_created ON workspace_audit_logs (actor_user_id, created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS workspace_audit_logs")
    op.execute("DROP TABLE IF EXISTS workspace_repository_permissions")
    op.execute("DROP TABLE IF EXISTS workspace_recovery_codes")
    op.execute("DROP TABLE IF EXISTS workspace_invitations")
    op.execute("DROP TABLE IF EXISTS workspace_sessions")
    op.execute("DROP TABLE IF EXISTS workspace_memberships")
    op.execute("DROP TABLE IF EXISTS workspace_users")
    op.execute("DROP TABLE IF EXISTS workspaces")
