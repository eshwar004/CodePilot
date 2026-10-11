from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey
from sqlalchemy import UUID as SQLAlchemyUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.class_model import Class


class Function(Base):
    __tablename__ = "functions"

    id: Mapped[UUID] = mapped_column(
        SQLAlchemyUUID(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id",ondelete="CASCADE"),
        nullable=False
    )

    class_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("classes.id",ondelete="CASCADE"),
        nullable=True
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

    document: Mapped["Document"] = relationship(
        back_populates="functions"
    )

    class_: Mapped["Class | None"] = relationship(
        back_populates="functions"
    )