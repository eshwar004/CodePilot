"""Static dependency edges between code chunks."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Float, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from database.base import Base


class Dependency(Base):
    __tablename__ = "dependencies"
    __table_args__ = (
        UniqueConstraint(
            "source_chunk_id", "target_chunk_id", "dependency_type", "unresolved_reference",
            name="uq_dependencies_edge",
        ),
        Index("ix_dependencies_source_chunk_id", "source_chunk_id"),
        Index("ix_dependencies_target_chunk_id", "target_chunk_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_chunk_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("code_chunks.id", ondelete="CASCADE"), nullable=False
    )
    target_chunk_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("code_chunks.id", ondelete="SET NULL")
    )
    dependency_type: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    resolution_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unresolved")
    unresolved_reference: Mapped[str | None] = mapped_column(String(1024))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    source: Mapped["CodeChunk"] = relationship(
        foreign_keys=[source_chunk_id], back_populates="outgoing_dependencies"
    )
    target: Mapped["CodeChunk | None"] = relationship(
        foreign_keys=[target_chunk_id], back_populates="incoming_dependencies"
    )
