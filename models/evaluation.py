"""Historical evaluation runs and per-experiment query results."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from database.base import Base


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        Index("ix_evaluation_runs_repository_started", "repository_id", "started_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    repository_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    repository_commit_sha: Mapped[str | None] = mapped_column(String(64))
    question: Mapped[str | None] = mapped_column(Text)
    dataset_metadata: Mapped[dict | None] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default="evaluation")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    configuration_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    repository: Mapped["Repository"] = relationship(back_populates="evaluation_runs")
    results: Mapped[list["ExperimentResult"]] = relationship(
        back_populates="evaluation_run", cascade="all, delete-orphan", passive_deletes=True
    )


class ExperimentResult(Base):
    __tablename__ = "experiment_results"
    __table_args__ = (
        Index("ix_experiment_results_run_name", "evaluation_run_id", "experiment_name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    evaluation_run_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    experiment_name: Mapped[str] = mapped_column(String(128), nullable=False)
    experiment_version: Mapped[str] = mapped_column(String(64), nullable=False, default="1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    answer: Mapped[str | None] = mapped_column(Text)
    root_cause: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[list | None] = mapped_column(JSON)
    suggested_fix: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(String(32))
    evidence_sufficient: Mapped[bool | None]
    retrieved_chunk_ids: Mapped[list | None] = mapped_column(JSON)
    retrieved_chunk_locations: Mapped[list | None] = mapped_column(JSON)
    ranked_chunk_ids: Mapped[list | None] = mapped_column(JSON)
    ranked_chunk_locations: Mapped[list | None] = mapped_column(JSON)
    selected_chunk_ids: Mapped[list | None] = mapped_column(JSON)
    retrieval_precision: Mapped[float | None] = mapped_column(Float)
    retrieval_recall: Mapped[float | None] = mapped_column(Float)
    chunk_precision_at_k: Mapped[float | None] = mapped_column(Float)
    chunk_recall_at_k: Mapped[float | None] = mapped_column(Float)
    chunk_f1_at_k: Mapped[float | None] = mapped_column(Float)
    ranked_chunk_precision: Mapped[float | None] = mapped_column(Float)
    ranked_chunk_recall: Mapped[float | None] = mapped_column(Float)
    ranked_chunk_f1: Mapped[float | None] = mapped_column(Float)
    file_precision: Mapped[float | None] = mapped_column(Float)
    file_recall: Mapped[float | None] = mapped_column(Float)
    file_f1: Mapped[float | None] = mapped_column(Float)
    ranked_file_precision: Mapped[float | None] = mapped_column(Float)
    ranked_file_recall: Mapped[float | None] = mapped_column(Float)
    ranked_file_f1: Mapped[float | None] = mapped_column(Float)
    selected_chunk_precision: Mapped[float | None] = mapped_column(Float)
    selected_chunk_recall: Mapped[float | None] = mapped_column(Float)
    selected_chunk_f1: Mapped[float | None] = mapped_column(Float)
    selected_file_precision: Mapped[float | None] = mapped_column(Float)
    selected_file_recall: Mapped[float | None] = mapped_column(Float)
    selected_file_f1: Mapped[float | None] = mapped_column(Float)
    answer_correctness_score: Mapped[float | None] = mapped_column(Float)
    evidence_grounding_score: Mapped[float | None] = mapped_column(Float)
    citation_correctness_score: Mapped[float | None] = mapped_column(Float)
    appropriate_abstention: Mapped[bool | None]
    correctness_score: Mapped[float | None] = mapped_column(Float)
    correctness_rubric_version: Mapped[str | None] = mapped_column(String(64))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    token_accounting: Mapped[dict | None] = mapped_column(JSON)
    retrieval_latency_ms: Mapped[float | None] = mapped_column(Float)
    ranking_latency_ms: Mapped[float | None] = mapped_column(Float)
    adaptive_latency_ms: Mapped[float | None] = mapped_column(Float)
    context_selection_latency_ms: Mapped[float | None] = mapped_column(Float)
    generation_latency_ms: Mapped[float | None] = mapped_column(Float)
    total_latency_ms: Mapped[float | None] = mapped_column(Float)
    llm_calls: Mapped[int | None] = mapped_column(Integer)
    retrieval_iterations: Mapped[int | None] = mapped_column(Integer)
    estimated_api_cost: Mapped[float | None] = mapped_column(Float)
    pricing_config_id: Mapped[str | None] = mapped_column(String(128))
    error_message: Mapped[str | None] = mapped_column(Text)
    configuration_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    evaluation_run: Mapped["EvaluationRun"] = relationship(back_populates="results")
