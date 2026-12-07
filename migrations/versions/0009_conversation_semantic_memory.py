"""Persist branch-scoped semantic conversation memories."""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from app.core.constants import EMBEDDING_DIMENSION

revision = "0009_conversation_memory"
down_revision = "0008_conversation_infrastructure"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_memories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("approach", sa.String(32), nullable=False),
        sa.Column("source_turn_id", sa.Uuid(), nullable=False),
        sa.Column("source_turn_number", sa.Integer(), nullable=False),
        sa.Column("repository_commit_sha", sa.String(64), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIMENSION), nullable=False),
        sa.Column("embedding_model", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_turn_id"], ["conversation_turns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "approach", "source_turn_id", name="uq_conversation_memory_turn_approach"),
    )
    op.create_index(
        "ix_conversation_memories_scope", "conversation_memories",
        ["conversation_id", "repository_id", "approach", "source_turn_number"],
    )


def downgrade() -> None:
    op.drop_index("ix_conversation_memories_scope", table_name="conversation_memories")
    op.drop_table("conversation_memories")
