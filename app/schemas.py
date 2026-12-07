"""Internal data models and validated API request/response schemas."""

from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings


class Chunk(BaseModel):
    id: str
    code: str
    file_path: Path
    chunk_type: Literal["module", "class", "function", "function_subchunk"] = "function"
    symbol_name: str | None = None
    function_name: str | None = None
    class_name: str | None = None
    module_name: str | None = None
    purpose: str | None = None
    embedding_text: str | None = None
    parent_chunk_id: str | None = None
    start_byte: int
    end_byte: int
    start_line: int = 1
    end_line: int = 1


class EmbeddedChunk(BaseModel):
    chunk: Chunk
    embedding: list[float]
    embedding_model: str
    embedding_dimension: int


class RepositoryRequest(BaseModel):
    url: str


class IndexRepositoryRequest(BaseModel):
    github_url: str = Field(min_length=1, max_length=512)
    branch: str = Field(default="main", min_length=1, max_length=255)


class RepositoryIndexResponse(BaseModel):
    repository_id: UUID
    ingestion_job_id: UUID
    status: Literal["pending", "processing", "pausing", "paused", "completed", "failed", "cancelled"]
    message: str


class RepositoryDeleteResponse(BaseModel):
    repository_id: UUID
    message: str


class IngestionStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    repository_id: UUID
    ingestion_job_id: UUID
    status: Literal["pending", "processing", "pausing", "paused", "completed", "failed", "cancelled"]
    current_stage: str | None
    progress: int
    files_processed: int
    files_skipped: int
    total_files: int
    current_file_path: str | None = None
    chunks_created: int
    error_message: str | None = None


class QueryEvidenceResponse(BaseModel):
    chunk_id: UUID
    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    claim: str
    quote: str


class GroundTruthFileRange(BaseModel):
    file_path: str = Field(min_length=1)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class EvaluationHumanLabels(BaseModel):
    """Optional human-verified answer labels, keyed by strategy in a dataset."""

    answer_correctness: float | None = Field(default=None, ge=0, le=1)
    evidence_grounding: float | None = Field(default=None, ge=0, le=1)
    citation_correctness: float | None = Field(default=None, ge=0, le=1)
    appropriate_abstention: bool | None = None


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class RepositoryQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=12000)
    token_budget: int = Field(default=6000, ge=1, le=128000)
    mode: Literal["normal", "evaluation"] = settings.default_query_mode
    conversation_context: list[ConversationMessage] = Field(default_factory=list, max_length=2000)
    ground_truth_chunk_ids: list[UUID] | None = None
    evaluation_question_id: str | None = Field(default=None, max_length=128)
    expected_answer_facts: list[str] | None = None
    expected_relevant_file_ranges: list[GroundTruthFileRange] | None = None
    expected_relevant_files: list[str] | None = Field(default=None, max_length=500)
    reference_answer: str | None = Field(default=None, max_length=12000)
    human_labels_by_experiment: dict[str, EvaluationHumanLabels] | None = None


class RepositoryQueryResponse(BaseModel):
    question: str
    answer: str
    root_cause: str | None
    evidence: list[QueryEvidenceResponse]
    suggested_fix: str | None
    confidence: Literal["high", "medium", "low"]
    evidence_sufficient: bool
    uncertainty: str | None
    approach: str
    repository_id: UUID
    repository_commit_sha: str | None
    retrieved_chunk_ids: list[UUID]
    retrieved_chunk_locations: list[dict] = Field(default_factory=list)
    ranked_chunk_ids: list[UUID] = Field(default_factory=list)
    ranked_chunk_locations: list[dict] = Field(default_factory=list)
    selected_chunk_ids: list[UUID]
    retrieval_iterations: int
    retrieval_latency_ms: float
    ranking_latency_ms: float = 0.0
    adaptive_latency_ms: float = 0.0
    context_selection_latency_ms: float = 0.0
    generation_latency_ms: float
    total_latency_ms: float
    llm_calls: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    token_usage_estimated: bool
    cached_input_tokens: int = 0
    token_accounting: dict = Field(default_factory=dict)


class ExperimentQueryResult(BaseModel):
    experiment_id: str
    experiment_name: str
    status: Literal["completed", "failed", "skipped"]
    answer: str | None = None
    root_cause: str | None = None
    evidence: list[QueryEvidenceResponse] = Field(default_factory=list)
    suggested_fix: str | None = None
    confidence: Literal["high", "medium", "low"] | None = None
    evidence_sufficient: bool | None = None
    retrieved_chunk_ids: list[UUID] = Field(default_factory=list)
    retrieved_chunk_locations: list[dict] = Field(default_factory=list)
    selected_chunk_ids: list[UUID] = Field(default_factory=list)
    ranked_chunk_ids: list[UUID] = Field(default_factory=list)
    ranked_chunk_locations: list[dict] = Field(default_factory=list)
    retrieval_precision: float | None = None
    retrieval_recall: float | None = None
    chunk_precision_at_k: float | None = None
    chunk_recall_at_k: float | None = None
    chunk_f1_at_k: float | None = None
    ranked_chunk_precision: float | None = None
    ranked_chunk_recall: float | None = None
    ranked_chunk_f1: float | None = None
    file_precision: float | None = None
    file_recall: float | None = None
    file_f1: float | None = None
    ranked_file_precision: float | None = None
    ranked_file_recall: float | None = None
    ranked_file_f1: float | None = None
    selected_chunk_precision: float | None = None
    selected_chunk_recall: float | None = None
    selected_chunk_f1: float | None = None
    selected_file_precision: float | None = None
    selected_file_recall: float | None = None
    selected_file_f1: float | None = None
    answer_correctness_score: float | None = None
    evidence_grounding_score: float | None = None
    citation_correctness_score: float | None = None
    appropriate_abstention: bool | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    retrieval_latency_ms: float | None = None
    ranking_latency_ms: float | None = None
    adaptive_latency_ms: float | None = None
    context_selection_latency_ms: float | None = None
    generation_latency_ms: float | None = None
    total_latency_ms: float | None = None
    llm_calls: int | None = None
    retrieval_iterations: int | None = None
    estimated_api_cost: float | None = None
    pricing_config_id: str | None = None
    error_details: str | None = None
    token_usage_estimated: bool | None = None
    cached_input_tokens: int | None = None
    token_accounting: dict = Field(default_factory=dict)
    metric_notes: list[str] = Field(default_factory=list)
    configuration: dict = Field(default_factory=dict)


class EvaluationQueryResponse(BaseModel):
    evaluation_run_id: UUID
    repository_id: UUID
    repository_commit_sha: str | None
    question: str
    reference_answer: str | None = None
    mode: Literal["evaluation"] = "evaluation"
    experiment_results: list[ExperimentQueryResult]
    comparison_summary: dict
    estimated_api_cost: float | None = None
    shared_embedding_estimated_api_cost: float | None = None
    pricing_config_id: str | None = None
    run_started_at: str
    run_completed_at: str
    total_evaluation_duration_ms: float


class ConversationCreateRequest(BaseModel):
    repository_id: UUID
    title: str | None = Field(default=None, max_length=200)
    mode: Literal["normal", "comparison"] = "normal"
    approach: Literal["experiment_1", "experiment_2", "experiment_3"] = "experiment_3"
    token_budget: int = Field(default=6000, ge=1, le=128000)
    ablation_preset: Literal["full", "no_rewrite", "no_memory", "no_summary", "no_dedup", "fixed_window", "no_evidence_reuse"] = "full"


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationTurnRequest(BaseModel):
    question: str = Field(min_length=1, max_length=12000)
    token_budget: int = Field(default=6000, ge=1, le=128000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class ConversationCitation(BaseModel):
    chunk_id: UUID
    file_path: str
    start_line: int
    end_line: int
    claim: str
    quote: str


class ConversationQueryRewrite(BaseModel):
    status: Literal["not_needed", "rewritten", "unchanged", "failed", "not_applicable", "disabled_by_ablation"]
    original_question: str
    retrieval_query: str
    reason: str
    latency_ms: float
    api_call_made: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_estimated: bool | None = None


class ConversationApproachResult(BaseModel):
    approach: Literal["experiment_1", "experiment_2", "experiment_3"]
    approach_name: str
    status: Literal["pending", "processing", "completed", "failed"]
    answer: str | None = None
    error_message: str | None = None
    evidence: list[ConversationCitation] = Field(default_factory=list)
    retrieved_chunk_ids: list[UUID] = Field(default_factory=list)
    ranked_chunk_ids: list[UUID] = Field(default_factory=list)
    selected_chunk_ids: list[UUID] = Field(default_factory=list)
    model_name: str | None = None
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_api_cost: float | None = None
    estimated_api_cost_available: bool | None = None
    token_usage_estimated: bool | None = None
    conversation_history_tokens: int | None = None
    retrieval_latency_ms: float | None = None
    ranking_latency_ms: float | None = None
    context_selection_latency_ms: float | None = None
    generation_latency_ms: float | None = None
    total_latency_ms: float | None = None
    metrics: dict = Field(default_factory=dict)
    configuration: dict = Field(default_factory=dict)
    query_rewrite: ConversationQueryRewrite | None = None
    conversation_memory: dict = Field(default_factory=dict)
    conversation_summary: dict = Field(default_factory=dict)
    context_allocation: dict = Field(default_factory=dict)
    usage_records: list[dict] = Field(default_factory=list)


class ConversationTurnResponse(BaseModel):
    id: UUID
    turn_number: int
    question: str
    status: Literal["pending", "processing", "completed", "partial", "failed"]
    created_at: str
    completed_at: str | None = None
    shared_input_tokens: int = 0
    shared_estimated_api_cost: float | None = None
    results: list[ConversationApproachResult] = Field(default_factory=list)


class ConversationSummaryResponse(BaseModel):
    id: UUID
    repository_id: UUID
    title: str
    mode: Literal["normal", "comparison"]
    selected_approach: str | None = None
    created_at: str
    updated_at: str
    turn_count: int = 0


class ConversationResponse(ConversationSummaryResponse):
    turns: list[ConversationTurnResponse] = Field(default_factory=list)


class ConversationMetricsResponse(BaseModel):
    conversation_id: UUID
    total_turns: int
    by_approach: dict[str, dict]
    shared_input_tokens: int
    shared_estimated_api_cost: float | None = None
    combined_estimated_api_cost: float | None = None
    pricing_config_id: str | None = None
    stage_usage: list[dict]


class Function(BaseModel):
    name: str
    class_name: str | None = None
    start_byte: int
    end_byte: int
    start_line: int = 1
    end_line: int = 1
    parameters: list[str] = Field(default_factory=list)
    docstring: str | None = None


class Class(BaseModel):
    name: str
    qualified_name: str | None = None
    start_byte: int
    end_byte: int
    start_line: int = 1
    end_line: int = 1
    bases: list[str] = Field(default_factory=list)
    docstring: str | None = None


class Import(BaseModel):
    module: str
    symbol: str | None = None
    alias: str | None = None
    is_from_import: bool = False
    line: int = 1
    start_byte: int = 0
    end_byte: int = 0


class Call(BaseModel):
    name: str
    callee: str
    receiver: str | None = None
    caller: str | None = None
    line: int
    start_byte: int
    end_byte: int


class ClassReference(BaseModel):
    name: str
    context: str | None = None
    kind: Literal["inheritance", "constructor_candidate", "annotation"]
    line: int
    start_byte: int
    end_byte: int


class DependencyEdge(BaseModel):
    source_chunk_id: str
    target_chunk_id: str | None = None
    dependency_type: str
    confidence: float | None = None
    resolution_status: Literal["resolved", "unresolved", "ambiguous"]
    unresolved_reference: str | None = None


class Document(BaseModel):
    path: Path
    content: str
    module_name: str | None = None
    module_docstring: str | None = None
    syntax_errors: list[str] = Field(default_factory=list)
    functions: list[Function] = Field(default_factory=list)
    classes: list[Class] = Field(default_factory=list)
    imports: list[Import] = Field(default_factory=list)
    calls: list[Call] = Field(default_factory=list)
    class_references: list[ClassReference] = Field(default_factory=list)
