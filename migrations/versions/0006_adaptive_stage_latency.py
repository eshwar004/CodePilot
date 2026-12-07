"""Separate adaptive reasoning latency from retrieval timing."""

from alembic import op
import sqlalchemy as sa

revision = "0006_adaptive_stage_latency"
down_revision = "0005_eval_token_accounting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    if "adaptive_latency_ms" not in existing:
        op.add_column("experiment_results", sa.Column("adaptive_latency_ms", sa.Float(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    if "adaptive_latency_ms" in existing:
        op.drop_column("experiment_results", "adaptive_latency_ms")
