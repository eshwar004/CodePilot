"""Hierarchical code chunks extracted from source documents."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func, literal_column
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from database.base import Base


class CodeChunk(Base):
    __tablename__ = "code_chunks"
    __table_args__ = (
        Index("ix_code_chunks_repository_id", "repository_id"),
        Index("ix_code_chunks_document_id", "document_id"),
        Index("ix_code_chunks_parent_chunk_id", "parent_chunk_id"),
        Index("ix_code_chunks_symbol_name", "symbol_name"),
        Index("ix_code_chunks_file_path", "file_path"),
        Index(
            "ix_code_chunks_fts",
            # Index expressions are rendered into DDL without bound parameters.
            # Keep the text-search configuration as SQL so PostgreSQL receives
            # to_tsvector('english', source_code) rather than an unrenderable
            # REGCONFIG bind parameter during migrations.
            func.to_tsvector(literal_column("'english'"), literal_column("source_code")),
            postgresql_using="gin",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    repository_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    parent_chunk_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("code_chunks.id", ondelete="CASCADE")
    )
    chunk_type: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol_name: Mapped[str | None] = mapped_column(String(512))
    class_name: Mapped[str | None] = mapped_column(String(512))
    module_name: Mapped[str | None] = mapped_column(String(512))
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    start_byte: Mapped[int] = mapped_column(Integer, nullable=False)
    end_byte: Mapped[int] = mapped_column(Integer, nullable=False)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="chunks")
    parent: Mapped["CodeChunk | None"] = relationship(
        back_populates="children", remote_side="CodeChunk.id"
    )
    children: Mapped[list["CodeChunk"]] = relationship(back_populates="parent")
    embedding: Mapped["Embedding | None"] = relationship(
        back_populates="chunk", cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )
    outgoing_dependencies: Mapped[list["Dependency"]] = relationship(
        foreign_keys="Dependency.source_chunk_id", back_populates="source",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    incoming_dependencies: Mapped[list["Dependency"]] = relationship(
        foreign_keys="Dependency.target_chunk_id", back_populates="target",
        passive_deletes=True,
    )
