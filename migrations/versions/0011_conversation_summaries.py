"""Add immutable, branch-specific conversation summary versions."""

from alembic import op
import sqlalchemy as sa

revision = "0011_conversation_summaries"
down_revision = "0010_memory_excerpt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_summaries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("approach", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("summarized_through_turn", sa.Integer(), nullable=False),
        sa.Column("source_turn_numbers", sa.JSON(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("usage_estimated", sa.Boolean(), nullable=True),
        sa.Column("estimated_api_cost", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "approach", "version", name="uq_conversation_summary_version"),
    )
    op.create_index("ix_conversation_summaries_latest", "conversation_summaries", ["conversation_id", "approach", "version"])


def downgrade() -> None:
    op.drop_index("ix_conversation_summaries_latest", table_name="conversation_summaries")
    op.drop_table("conversation_summaries")
