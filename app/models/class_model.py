from uuid import UUID, uuid4

from sqlalchemy import ForeignKey
from sqlalchemy import UUID as SQLAlchemyUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

from typing import TYPE_CHECKING

from sqlalchemy.orm import relationship

if TYPE_CHECKING:
    from app.models.document import Document


class Class(Base):
    __tablename__ = "classes"

    id: Mapped[UUID] = mapped_column(
        SQLAlchemyUUID(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False
    )

    name: Mapped[str] = mapped_column(
        nullable=False
    )

    start_byte: Mapped[int] = mapped_column(
        nullable=False
    )

    end_byte: Mapped[int] = mapped_column(
        nullable=False
    ) 
    # back_populates
    document: Mapped["Document"] = relationship(
        back_populates="classes"
    )

    functions: Mapped[list["Function"]] = relationship(
        back_populates="class_"
    )