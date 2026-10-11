"""add class function cascade

Revision ID: ab4e4b5177e9

Revises: 0326ada1cc45

Create Date: 2026-09-16 05:09:40.166993
"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "ab4e4b5177e9"
down_revision: Union[str, Sequence[str], None] = "0326ada1cc45"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # documents -> repositories
    op.drop_constraint(
        "documents_repository_id_fkey",
        "documents",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "documents_repository_id_fkey",
        "documents",
        "repositories",
        ["repository_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # functions -> classes
    op.drop_constraint(
        "functions_class_id_fkey",
        "functions",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "functions_class_id_fkey",
        "functions",
        "classes",
        ["class_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Downgrade schema."""

    # functions -> classes
    op.drop_constraint(
        "functions_class_id_fkey",
        "functions",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "functions_class_id_fkey",
        "functions",
        "classes",
        ["class_id"],
        ["id"],
    )

    # documents -> repositories
    op.drop_constraint(
        "documents_repository_id_fkey",
        "documents",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "documents_repository_id_fkey",
        "documents",
        "repositories",
        ["repository_id"],
        ["id"],
    )