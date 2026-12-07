"""Persist explicit retrieval/context metrics and non-overlapping stage timings."""

from alembic import op
import sqlalchemy as sa

revision = "0004_eval_metrics_latency"
down_revision = "0003_files_skipped"
branch_labels = None
depends_on = None


FLOAT_COLUMNS = (
    "chunk_precision_at_k", "chunk_recall_at_k", "chunk_f1_at_k",
    "ranked_chunk_precision", "ranked_chunk_recall", "ranked_chunk_f1",
    "file_precision", "file_recall", "file_f1",
    "ranked_file_precision", "ranked_file_recall", "ranked_file_f1",
    "selected_chunk_precision", "selected_chunk_recall", "selected_chunk_f1",
    "selected_file_precision", "selected_file_recall", "selected_file_f1",
    "answer_correctness_score", "evidence_grounding_score", "citation_correctness_score",
    "ranking_latency_ms", "context_selection_latency_ms",
)


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    for name in FLOAT_COLUMNS:
        if name not in existing:
            op.add_column("experiment_results", sa.Column(name, sa.Float(), nullable=True))
    if "appropriate_abstention" not in existing:
        op.add_column("experiment_results", sa.Column("appropriate_abstention", sa.Boolean(), nullable=True))
    if "ranked_chunk_ids" not in existing:
        op.add_column("experiment_results", sa.Column("ranked_chunk_ids", sa.JSON(), nullable=True))
    if "ranked_chunk_locations" not in existing:
        op.add_column("experiment_results", sa.Column("ranked_chunk_locations", sa.JSON(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    for name in (*FLOAT_COLUMNS, "appropriate_abstention", "ranked_chunk_ids", "ranked_chunk_locations"):
        if name in existing:
            op.drop_column("experiment_results", name)
