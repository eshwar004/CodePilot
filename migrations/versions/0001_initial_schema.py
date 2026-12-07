"""Create the CodePilot repository, indexing, and evaluation schema.

Revision ID: 0001_initial_schema
Revises:
"""

from alembic import op

from database.base import Base
import models  # noqa: F401 - registers all tables on Base.metadata

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
