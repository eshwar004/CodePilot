"""Validated answer generation and citation response models."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EvidenceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: UUID
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    claim: str
    quote: str


class DraftEvidenceCitation(BaseModel):
    """Model-selected evidence claim; source quote and location are backend-derived."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: UUID
    claim: str


class AnswerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    root_cause: str | None
    evidence: list[DraftEvidenceCitation]
    suggested_fix: str | None
    confidence: Literal["high", "medium", "low"]
    evidence_sufficient: bool
    uncertainty: str | None


class AnswerContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    root_cause: str | None
    evidence: list[EvidenceCitation]
    suggested_fix: str | None
    confidence: Literal["high", "medium", "low"]
    evidence_sufficient: bool
    uncertainty: str | None


class GeneratedAnswer(AnswerContent):
    input_tokens: int
    output_tokens: int
    total_tokens: int
    token_usage_estimated: bool
    retrieval_iterations: int
    selected_chunk_ids: list[UUID]
    model: str
    generation_latency_ms: float
    llm_calls: int = 1
    cached_input_tokens: int = 0
    token_accounting: dict = Field(default_factory=dict)
