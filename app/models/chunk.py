from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Text
from sqlalchemy import UUID as SQLAlchemyUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.function import Function
    from app.models.embedding import Embedding


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[UUID] = mapped_column(
        SQLAlchemyUUID(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False
    )

    function_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("functions.id", ondelete="CASCADE"),
        nullable=True
    )

    code: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    start_byte: Mapped[int] = mapped_column(
        nullable=False
    )

    end_byte: Mapped[int] = mapped_column(
        nullable=False
    )


    embedding: Mapped["Embedding"] = relationship(
        back_populates="chunk"
    )
    document: Mapped["Document"] = relationship(
        back_populates="chunks"
    )

    function: Mapped["Function | None"] = relationship()