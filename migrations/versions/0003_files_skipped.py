"""Track source files skipped by ingestion parsing."""

from alembic import op
import sqlalchemy as sa

revision = "0003_files_skipped"
down_revision = "0002_current_parsing_file"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The first project migration builds tables from current ORM metadata, so
    # fresh databases may already include this column when this revision runs.
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("ingestion_jobs")}
    if "files_skipped" not in columns:
        op.add_column(
            "ingestion_jobs",
            sa.Column("files_skipped", sa.Integer(), nullable=False, server_default="0"),
        )
        op.alter_column("ingestion_jobs", "files_skipped", server_default=None)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "files_skipped" in {column["name"] for column in inspector.get_columns("ingestion_jobs")}:
        op.drop_column("ingestion_jobs", "files_skipped")
