"""Persist ranked candidate metrics for evaluation experiments."""

from alembic import op
import sqlalchemy as sa

revision = "0007_ranked_retrieval_metrics"
down_revision = "0006_adaptive_stage_latency"
branch_labels = None
depends_on = None


_COLUMNS = (
    "ranked_chunk_precision",
    "ranked_chunk_recall",
    "ranked_chunk_f1",
    "ranked_file_precision",
    "ranked_file_recall",
    "ranked_file_f1",
)


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    for name in _COLUMNS:
        if name not in existing:
            op.add_column("experiment_results", sa.Column(name, sa.Float(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    for name in reversed(_COLUMNS):
        if name in existing:
            op.drop_column("experiment_results", name)
