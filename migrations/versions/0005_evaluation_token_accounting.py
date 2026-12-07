"""Persist stage-level token accounting and cached input usage."""

from alembic import op
import sqlalchemy as sa

revision = "0005_eval_token_accounting"
down_revision = "0004_eval_metrics_latency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    if "cached_input_tokens" not in existing:
        op.add_column("experiment_results", sa.Column("cached_input_tokens", sa.Integer(), nullable=True))
    if "token_accounting" not in existing:
        op.add_column("experiment_results", sa.Column("token_accounting", sa.JSON(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("experiment_results")}
    for name in ("token_accounting", "cached_input_tokens"):
        if name in existing:
            op.drop_column("experiment_results", name)
