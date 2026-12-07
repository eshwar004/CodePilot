"""Expose the file currently being parsed for ingestion progress."""

from alembic import op
import sqlalchemy as sa

revision = "0002_current_parsing_file"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The first project migration builds tables from current ORM metadata, so
    # fresh databases may already include this column by the time this runs.
    inspector = sa.inspect(op.get_bind())
    if "current_file_path" not in {column["name"] for column in inspector.get_columns("ingestion_jobs")}:
        op.add_column("ingestion_jobs", sa.Column("current_file_path", sa.Text(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "current_file_path" in {column["name"] for column in inspector.get_columns("ingestion_jobs")}:
        op.drop_column("ingestion_jobs", "current_file_path")
