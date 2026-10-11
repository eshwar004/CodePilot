"""add cascade foreign keys

Revision ID: 0326ada1cc45
Revises: 69d3bf0f7fcf
Create Date: 2026-09-16 04:30:48.937586
"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "0326ada1cc45"
down_revision: Union[str, Sequence[str], None] = "69d3bf0f7fcf"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # chunks -> documents
    op.drop_constraint(
        "chunks_document_id_fkey",
        "chunks",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "chunks_document_id_fkey",
        "chunks",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # classes -> documents
    op.drop_constraint(
        "classes_document_id_fkey",
        "classes",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "classes_document_id_fkey",
        "classes",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # embeddings -> chunks
    op.drop_constraint(
        "embeddings_chunk_id_fkey",
        "embeddings",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "embeddings_chunk_id_fkey",
        "embeddings",
        "chunks",
        ["chunk_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # functions -> documents
    op.drop_constraint(
        "functions_document_id_fkey",
        "functions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "functions_document_id_fkey",
        "functions",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # imports -> documents
    op.drop_constraint(
        "imports_document_id_fkey",
        "imports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "imports_document_id_fkey",
        "imports",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Downgrade schema."""

    # imports -> documents
    op.drop_constraint(
        "imports_document_id_fkey",
        "imports",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "imports_document_id_fkey",
        "imports",
        "documents",
        ["document_id"],
        ["id"],
    )

    # functions -> documents
    op.drop_constraint(
        "functions_document_id_fkey",
        "functions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "functions_document_id_fkey",
        "functions",
        "documents",
        ["document_id"],
        ["id"],
    )

    # embeddings -> chunks
    op.drop_constraint(
        "embeddings_chunk_id_fkey",
        "embeddings",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "embeddings_chunk_id_fkey",
        "embeddings",
        "chunks",
        ["chunk_id"],
        ["id"],
    )

    # classes -> documents
    op.drop_constraint(
        "classes_document_id_fkey",
        "classes",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "classes_document_id_fkey",
        "classes",
        "documents",
        ["document_id"],
        ["id"],
    )

    # chunks -> documents
    op.drop_constraint(
        "chunks_document_id_fkey",
        "chunks",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "chunks_document_id_fkey",
        "chunks",
        "documents",
        ["document_id"],
        ["id"],
    )