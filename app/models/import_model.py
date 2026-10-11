from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey
from sqlalchemy import UUID as SQLAlchemyUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document


class Import(Base):
    __tablename__ = "imports"

    id: Mapped[UUID] = mapped_column(
        SQLAlchemyUUID(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id",ondelete="CASCADE"),
        nullable=False
    )

    module: Mapped[str] = mapped_column(
        nullable=False
    )

    symbol: Mapped[str | None] = mapped_column(
        nullable=True
    )

    document: Mapped["Document"] = relationship(
        back_populates="imports"
    )