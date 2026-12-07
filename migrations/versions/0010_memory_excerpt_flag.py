"""Record whether a semantic memory stores a bounded excerpt."""

from alembic import op
import sqlalchemy as sa

revision = "0010_memory_excerpt"
down_revision = "0009_conversation_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversation_memories",
        sa.Column("content_truncated", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("conversation_memories", "content_truncated")
