"""Persistent repository conversations and independent experimental branches."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, Float, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid
from pgvector.sqlalchemy import Vector

from app.core.constants import EMBEDDING_DIMENSION
from database.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_repository_updated", "repository_id", "updated_at"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    repository_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New conversation")
    mode: Mapped[str] = mapped_column(String(24), nullable=False, default="normal")
    selected_approach: Mapped[str | None] = mapped_column(String(32))
    configuration_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    threads: Mapped[list["ConversationThread"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True
    )
    turns: Mapped[list["ConversationTurn"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True
    )


class ConversationThread(Base):
    __tablename__ = "conversation_threads"
    __table_args__ = (UniqueConstraint("conversation_id", "approach", name="uq_conversation_thread_approach"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    approach: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    conversation: Mapped[Conversation] = relationship(back_populates="threads")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="thread", cascade="all, delete-orphan", passive_deletes=True
    )


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "turn_number", name="uq_conversation_turn_number"),
        UniqueConstraint("conversation_id", "idempotency_key", name="uq_conversation_idempotency_key"),
        Index("ix_conversation_turns_conversation_created", "conversation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    configuration_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    conversation: Mapped[Conversation] = relationship(back_populates="turns")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="turn", cascade="all, delete-orphan", passive_deletes=True
    )
    usage_records: Mapped[list["ConversationUsageRecord"]] = relationship(
        back_populates="turn", cascade="all, delete-orphan", passive_deletes=True
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        UniqueConstraint("turn_id", "thread_id", "role", name="uq_conversation_message_turn_thread_role"),
        Index("ix_conversation_messages_thread_created", "thread_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    turn_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversation_turns.id", ondelete="CASCADE"), nullable=False
    )
    thread_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversation_threads.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    error_message: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[list | None] = mapped_column(JSON)
    retrieved_chunk_ids: Mapped[list | None] = mapped_column(JSON)
    ranked_chunk_ids: Mapped[list | None] = mapped_column(JSON)
    selected_chunk_ids: Mapped[list | None] = mapped_column(JSON)
    model_name: Mapped[str | None] = mapped_column(String(128))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_api_cost: Mapped[float | None] = mapped_column(Float)
    token_usage_estimated: Mapped[bool | None]
    retrieval_latency_ms: Mapped[float | None] = mapped_column(Float)
    ranking_latency_ms: Mapped[float | None] = mapped_column(Float)
    context_selection_latency_ms: Mapped[float | None] = mapped_column(Float)
    generation_latency_ms: Mapped[float | None] = mapped_column(Float)
    total_latency_ms: Mapped[float | None] = mapped_column(Float)
    metrics: Mapped[dict | None] = mapped_column(JSON)
    configuration_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    turn: Mapped[ConversationTurn] = relationship(back_populates="messages")
    thread: Mapped[ConversationThread] = relationship(back_populates="messages")
    usage_records: Mapped[list["ConversationUsageRecord"]] = relationship(
        back_populates="message", cascade="all, delete-orphan", passive_deletes=True
    )


class ConversationUsageRecord(Base):
    __tablename__ = "conversation_usage_records"
    __table_args__ = (
        UniqueConstraint("turn_id", "stage", "attempt_number", "approach", name="uq_conversation_usage_attempt"),
        Index("ix_conversation_usage_turn_stage", "turn_id", "stage"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    turn_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversation_turns.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversation_messages.id", ondelete="CASCADE")
    )
    approach: Mapped[str | None] = mapped_column(String(32))
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="openai")
    model_name: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="started")
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_estimated: Mapped[bool | None]
    estimated_api_cost: Mapped[float | None] = mapped_column(Float)
    pricing_config_id: Mapped[str | None] = mapped_column(String(128))
    latency_ms: Mapped[float | None] = mapped_column(Float)
    provider_request_id: Mapped[str | None] = mapped_column(String(128))
    error_message: Mapped[str | None] = mapped_column(Text)
    usage_details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    turn: Mapped[ConversationTurn] = relationship(back_populates="usage_records")
    message: Mapped[ConversationMessage | None] = relationship(back_populates="usage_records")


class ConversationMemory(Base):
    """Semantic index of one completed assistant turn, isolated per branch."""
    __tablename__ = "conversation_memories"
    __table_args__ = (
        UniqueConstraint("conversation_id", "approach", "source_turn_id", name="uq_conversation_memory_turn_approach"),
        Index("ix_conversation_memories_scope", "conversation_id", "repository_id", "approach", "source_turn_number"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    approach: Mapped[str] = mapped_column(String(32), nullable=False)
    source_turn_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversation_turns.id", ondelete="CASCADE"), nullable=False
    )
    source_turn_number: Mapped[int] = mapped_column(Integer, nullable=False)
    repository_commit_sha: Mapped[str | None] = mapped_column(String(64))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSION), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConversationSummaryRecord(Base):
    """Immutable, versioned extractive-validated summary snapshots per branch."""
    __tablename__ = "conversation_summaries"
    __table_args__ = (
        UniqueConstraint("conversation_id", "approach", "version", name="uq_conversation_summary_version"),
        Index("ix_conversation_summaries_latest", "conversation_id", "approach", "version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    approach: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    summarized_through_turn: Mapped[int] = mapped_column(Integer, nullable=False)
    source_turn_numbers: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    facts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_estimated: Mapped[bool | None] = mapped_column(Boolean)
    estimated_api_cost: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
