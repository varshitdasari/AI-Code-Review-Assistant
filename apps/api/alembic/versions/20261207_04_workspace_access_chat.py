"""Phase 6 Stage 3/4 repository access and team chat tables."""
from alembic import op
import sqlalchemy as sa

revision = "20261207_04"
down_revision = "20261207_03"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table("workspace_chat_channels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False), sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("channel_type", sa.String(16), nullable=False), sa.Column("direct_key", sa.String(80)),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("workspace_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("workspace_id", "slug", name="uq_workspace_chat_channel_slug"),
        sa.UniqueConstraint("workspace_id", "direct_key", name="uq_workspace_chat_channel_direct_key"),
        sa.CheckConstraint("channel_type IN ('public','private','direct')", name="ck_workspace_chat_channel_type"))
    op.create_index("ix_workspace_chat_channels_workspace_type", "workspace_chat_channels", ["workspace_id", "channel_type"])
    op.create_table("workspace_chat_channel_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel_id", sa.Integer(), sa.ForeignKey("workspace_chat_channels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("workspace_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("added_by_user_id", sa.Integer(), sa.ForeignKey("workspace_users.id", ondelete="SET NULL")),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False), sa.Column("last_read_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("channel_id", "user_id", name="uq_workspace_chat_channel_member"))
    op.create_index("ix_workspace_chat_channel_members_user", "workspace_chat_channel_members", ["user_id", "channel_id"])
    op.create_table("workspace_chat_messages",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("channel_id", sa.Integer(), sa.ForeignKey("workspace_chat_channels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sender_user_id", sa.Integer(), sa.ForeignKey("workspace_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True)), sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_index("ix_workspace_chat_messages_channel_created", "workspace_chat_messages", ["channel_id", "created_at", "id"])
    op.create_index("ix_workspace_chat_messages_sender_created", "workspace_chat_messages", ["sender_user_id", "created_at"])

def downgrade() -> None:
    op.drop_index("ix_workspace_chat_messages_sender_created", table_name="workspace_chat_messages")
    op.drop_index("ix_workspace_chat_messages_channel_created", table_name="workspace_chat_messages")
    op.drop_table("workspace_chat_messages")
    op.drop_index("ix_workspace_chat_channel_members_user", table_name="workspace_chat_channel_members")
    op.drop_table("workspace_chat_channel_members")
    op.drop_index("ix_workspace_chat_channels_workspace_type", table_name="workspace_chat_channels")
    op.drop_table("workspace_chat_channels")
