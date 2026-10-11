from datetime import datetime
from uuid import UUID, uuid4
import app.models

from sqlalchemy import ForeignKey, Text, UniqueConstraint
from sqlalchemy import UUID as SQLAlchemyUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

from typing import TYPE_CHECKING

from sqlalchemy.orm import relationship

if TYPE_CHECKING:
    from app.models.repository import Repository
    from app.models.class_model import Class
    from app.models.function import Function
    from app.models.import_model import Import
    from app.models.chunk import Chunk

class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint(
            "repository_id",
            "path",
            name="uq_document_repository_path"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        SQLAlchemyUUID(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False
    )

    path: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=datetime.now
    )

    # back_populates
    repository: Mapped["Repository"] = relationship(
        back_populates="documents"
    )

    classes: Mapped[list["Class"]] = relationship(
        back_populates="document"
    )

    functions: Mapped[list["Function"]] = relationship(
        back_populates="document"
    )

    imports: Mapped[list["Import"]] = relationship(
        back_populates="document"
    )

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document"
    )