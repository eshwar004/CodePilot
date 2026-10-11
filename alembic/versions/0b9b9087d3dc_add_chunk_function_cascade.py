"""add chunk function cascade

Revision ID: 0b9b9087d3dc
Revises: ab4e4b5177e9
Create Date: 2026-09-16 05:29:26.038483

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0b9b9087d3dc'
down_revision: Union[str, Sequence[str], None] = 'ab4e4b5177e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "chunks_function_id_fkey",
        "chunks",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "fk_chunks_function_id",
        "chunks",
        "functions",
        ["function_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_chunks_function_id",
        "chunks",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "chunks_function_id_fkey",
        "chunks",
        "functions",
        ["function_id"],
        ["id"],
    )