"""Persistent conversations, independent approach threads, and usage records."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0008_conversation_infrastructure"
down_revision = "0007_ranked_retrieval_metrics"
branch_labels = None
depends_on = None


def _create_table_if_missing(name: str, *columns, **kwargs) -> bool:
    """0001 creates tables from live ORM metadata on fresh databases."""
    if name in inspect(op.get_bind()).get_table_names():
        return False
    op.create_table(name, *columns, **kwargs)
    return True


def _create_index_if_missing(name: str, table: str, columns: list[str]) -> None:
    indexes = {item["name"] for item in inspect(op.get_bind()).get_indexes(table)}
    if name not in indexes:
        op.create_index(name, table, columns)


def upgrade() -> None:
    _create_table_if_missing(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("mode", sa.String(24), nullable=False),
        sa.Column("selected_approach", sa.String(32), nullable=True),
        sa.Column("configuration_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    _create_index_if_missing("ix_conversations_repository_updated", "conversations", ["repository_id", "updated_at"])

    _create_table_if_missing(
        "conversation_threads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("approach", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "approach", name="uq_conversation_thread_approach"),
    )
    _create_index_if_missing("ix_conversation_threads_conversation_id", "conversation_threads", ["conversation_id"])

    _create_table_if_missing(
        "conversation_turns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("turn_number", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("configuration_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "turn_number", name="uq_conversation_turn_number"),
        sa.UniqueConstraint("conversation_id", "idempotency_key", name="uq_conversation_idempotency_key"),
    )
    _create_index_if_missing("ix_conversation_turns_conversation_created", "conversation_turns", ["conversation_id", "created_at"])

    _create_table_if_missing(
        "conversation_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("retrieved_chunk_ids", sa.JSON(), nullable=True),
        sa.Column("ranked_chunk_ids", sa.JSON(), nullable=True),
        sa.Column("selected_chunk_ids", sa.JSON(), nullable=True),
        sa.Column("model_name", sa.String(128), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_api_cost", sa.Float(), nullable=True),
        sa.Column("token_usage_estimated", sa.Boolean(), nullable=True),
        sa.Column("retrieval_latency_ms", sa.Float(), nullable=True),
        sa.Column("ranking_latency_ms", sa.Float(), nullable=True),
        sa.Column("context_selection_latency_ms", sa.Float(), nullable=True),
        sa.Column("generation_latency_ms", sa.Float(), nullable=True),
        sa.Column("total_latency_ms", sa.Float(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("configuration_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["turn_id"], ["conversation_turns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["thread_id"], ["conversation_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("turn_id", "thread_id", "role", name="uq_conversation_message_turn_thread_role"),
    )
    _create_index_if_missing("ix_conversation_messages_thread_created", "conversation_messages", ["thread_id", "created_at"])

    _create_table_if_missing(
        "conversation_usage_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("approach", sa.String(32), nullable=True),
        sa.Column("stage", sa.String(64), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model_name", sa.String(128), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("usage_estimated", sa.Boolean(), nullable=True),
        sa.Column("estimated_api_cost", sa.Float(), nullable=True),
        sa.Column("pricing_config_id", sa.String(128), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("provider_request_id", sa.String(128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("usage_details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["turn_id"], ["conversation_turns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["conversation_messages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("turn_id", "stage", "attempt_number", "approach", name="uq_conversation_usage_attempt"),
    )
    _create_index_if_missing("ix_conversation_usage_turn_stage", "conversation_usage_records", ["turn_id", "stage"])


def downgrade() -> None:
    op.drop_index("ix_conversation_usage_turn_stage", table_name="conversation_usage_records")
    op.drop_table("conversation_usage_records")
    op.drop_index("ix_conversation_messages_thread_created", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index("ix_conversation_turns_conversation_created", table_name="conversation_turns")
    op.drop_table("conversation_turns")
    op.drop_index("ix_conversation_threads_conversation_id", table_name="conversation_threads")
    op.drop_table("conversation_threads")
    op.drop_index("ix_conversations_repository_updated", table_name="conversations")
    op.drop_table("conversations")
