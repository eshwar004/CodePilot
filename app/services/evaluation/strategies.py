"""Independent Experiment 1, 2, and 3 strategies with a shared result contract."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from time import perf_counter
from typing import Any, Callable, Protocol
from uuid import UUID

from app.core.config import settings
from app.services.generation.answer_generator import AnswerGenerator, SYSTEM_PROMPT
from app.services.generation.schemas import EvidenceCitation
from app.services.retrieval.context_selector import ContextSelector
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk
from app.schemas import RepositoryQueryRequest as RepositoryQueryRequestCompat


@dataclass(frozen=True)
class ExperimentInput:
    db: Any
    repository: Any
    question: str
    token_budget: int
    ground_truth_chunk_ids: list[UUID] | None = None
    query_embedding_service: Any | None = None
    conversation_context: list[dict[str, str]] = field(default_factory=list)
    usage_callback: Callable[[dict[str, Any]], None] | None = None
    retrieval_query: str | None = None
    reused_ranked_candidates: list[RankedChunk] | None = None


@dataclass(frozen=True)
class ExperimentExecution:
    experiment_id: str
    experiment_name: str
    answer: str
    root_cause: str | None
    evidence: list[EvidenceCitation]
    suggested_fix: str | None
    confidence: str
    evidence_sufficient: bool
    retrieved_chunk_ids: list[UUID]
    retrieved_chunk_locations: list[dict]
    ranked_chunk_ids: list[UUID]
    ranked_chunk_locations: list[dict]
    selected_chunk_ids: list[UUID]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    retrieval_latency_ms: float
    ranking_latency_ms: float
    context_selection_latency_ms: float
    generation_latency_ms: float
    total_latency_ms: float
    llm_calls: int
    retrieval_iterations: int
    token_usage_estimated: bool
    configuration: dict
    adaptive_latency_ms: float = 0.0
    cached_input_tokens: int = 0
    token_accounting: dict = field(default_factory=dict)


class ExperimentStrategy(Protocol):
    experiment_id: str
    experiment_name: str

    def run(self, request: ExperimentInput) -> ExperimentExecution: ...


def _ranked_from_retrieved(results: list[RetrievedChunk]) -> list[RankedChunk]:
    max_score = max((item.score for item in results), default=0.0)
    return [
        RankedChunk(
            chunk=result,
            keyword_rank=None,
            semantic_rank=rank,
            rrf_score=0.0,
            final_score=result.score / max_score if max_score > 0 else 0.0,
        )
        for rank, result in enumerate(results, start=1)
    ]


def _select_in_rank_order(question: str, candidates: list[RankedChunk], budget: int):
    """Deterministic relevance-order fit; used by Experiments 1 and 2 only."""
    selector = ContextSelector(
        token_budget=budget,
        reserved_output_tokens=settings.reserved_output_tokens,
        system_instruction_reserve=0,
        mmr_lambda=1.0,
        dependency_coverage_weight=0.0,
        hierarchy_context_bonus=0.0,
    )
    return selector.select(
        question,
        candidates,
        system_instructions=SYSTEM_PROMPT,
        token_budget=budget,
    )


def _select_with_answer_budget(
    question: str,
    candidates: list[RankedChunk],
    budget: int,
    conversation_context: list[dict[str, str]] | None = None,
):
    """Reduce selected evidence until the exact serialized answer prompt fits."""
    input_ceiling = budget - settings.reserved_output_tokens
    selection_budget = budget
    for _ in range(12):
        context = _select_in_rank_order(question, candidates, selection_budget)
        # Preserve the actual caller budget for AnswerGenerator's final guard.
        context = replace(context, total_token_budget=budget)
        estimated = AnswerGenerator.estimate_prompt_input_tokens(
            question, context, assessment=None, conversation_context=conversation_context
        )
        if estimated <= input_ceiling:
            return context
        overflow = estimated - input_ceiling
        selection_budget -= max(64, overflow + 64)
        if selection_budget <= 0:
            break
    raise ValueError(
        ("Conversation context overflow: full history and repository evidence exceed the token budget. "
         "Start a new conversation or increase the budget." if conversation_context else
         "Could not fit the selected evidence and answer instructions within the token budget. "
         "Increase the budget or shorten the question.")
    )


def _answer_result(
    *,
    experiment_id: str,
    experiment_name: str,
    generated,
    retrieved_ids: list[UUID],
    retrieved_locations: list[dict] | None = None,
    ranked_ids: list[UUID] | None = None,
    ranked_locations: list[dict] | None = None,
    retrieval_latency_ms: float,
    ranking_latency_ms: float = 0.0,
    context_selection_latency_ms: float = 0.0,
    adaptive_latency_ms: float = 0.0,
    configuration: dict,
    retrieval_iterations: int = 1,
    selected_context: Any | None = None,
) -> ExperimentExecution:
    token_accounting = dict(generated.token_accounting)
    if selected_context is not None:
        token_accounting.update({
            "duplicate_chunks_detected": selected_context.duplicate_chunks_detected,
            "redundant_code_context_tokens_removed": selected_context.redundant_tokens_removed,
            "context_candidates_dropped_for_budget": len(selected_context.dropped_chunk_ids),
        })
    return ExperimentExecution(
        experiment_id=experiment_id,
        experiment_name=experiment_name,
        answer=generated.answer,
        root_cause=generated.root_cause,
        evidence=generated.evidence,
        suggested_fix=generated.suggested_fix,
        confidence=generated.confidence,
        evidence_sufficient=generated.evidence_sufficient,
        retrieved_chunk_ids=retrieved_ids,
        retrieved_chunk_locations=retrieved_locations or [],
        ranked_chunk_ids=ranked_ids or retrieved_ids,
        ranked_chunk_locations=ranked_locations or retrieved_locations or [],
        selected_chunk_ids=generated.selected_chunk_ids,
        input_tokens=generated.input_tokens,
        output_tokens=generated.output_tokens,
        total_tokens=generated.total_tokens,
        retrieval_latency_ms=retrieval_latency_ms,
        ranking_latency_ms=ranking_latency_ms,
        adaptive_latency_ms=adaptive_latency_ms,
        context_selection_latency_ms=context_selection_latency_ms,
        generation_latency_ms=generated.generation_latency_ms,
        total_latency_ms=(
            retrieval_latency_ms + ranking_latency_ms + context_selection_latency_ms
            + generated.generation_latency_ms
        ),
        llm_calls=generated.llm_calls,
        retrieval_iterations=retrieval_iterations,
        token_usage_estimated=generated.token_usage_estimated,
        configuration=configuration,
        cached_input_tokens=generated.cached_input_tokens,
        token_accounting=token_accounting,
    )


class BaselineTopKExperiment:
    experiment_id = "experiment_1"
    experiment_name = "Traditional Top-K Retrieval"
    version = "1"

    def __init__(self, retriever: Any | None = None, answer_generator: AnswerGenerator | None = None):
        self.retriever = retriever
        self.answer_generator = answer_generator or AnswerGenerator()

    def run(self, request: ExperimentInput) -> ExperimentExecution:
        if self.retriever is None:
            from app.services.retrieval.semantic_retriever import SemanticRetriever

            self.retriever = SemanticRetriever(request.db, request.query_embedding_service)
        started = perf_counter()
        if request.reused_ranked_candidates is None:
            retrieved = self.retriever.retrieve(
                request.repository.id, request.question, limit=settings.experiment1_top_k
            )
            retrieval_ms = (perf_counter() - started) * 1000
            ranking_started = perf_counter()
            candidates = _ranked_from_retrieved(retrieved)
            ranking_ms = (perf_counter() - ranking_started) * 1000
        else:
            candidates = list(request.reused_ranked_candidates)
            retrieved = [item.chunk for item in candidates]
            retrieval_ms = 0.0
            ranking_ms = 0.0
        selection_started = perf_counter()
        context = _select_with_answer_budget(
            request.question, candidates, request.token_budget, request.conversation_context
        )
        selection_ms = (perf_counter() - selection_started) * 1000
        generation_options = {}
        if request.conversation_context:
            generation_options["conversation_context"] = request.conversation_context
        if request.usage_callback:
            generation_options["usage_callback"] = request.usage_callback
        generated = self.answer_generator.generate(
            request.question,
            context,
            assessment=None,  # Baseline explicitly does not run evidence sufficiency checks.
            retrieval_iterations=1,
            **generation_options,
        )
        return _answer_result(
            experiment_id=self.experiment_id,
            experiment_name=self.experiment_name,
            generated=generated,
            retrieved_ids=[item.chunk_id for item in retrieved],
            ranked_ids=[item.chunk.chunk_id for item in candidates],
            ranked_locations=[
                {"chunk_id": str(item.chunk.chunk_id), "file_path": item.chunk.file_path,
                 "start_line": item.chunk.start_line, "end_line": item.chunk.end_line}
                for item in candidates
            ],
            retrieved_locations=[
                {
                    "chunk_id": str(item.chunk_id),
                    "file_path": item.file_path,
                    "start_line": item.start_line,
                    "end_line": item.end_line,
                }
                for item in retrieved
            ],
            retrieval_latency_ms=retrieval_ms,
            ranking_latency_ms=ranking_ms,
            context_selection_latency_ms=selection_ms,
            configuration={"version": self.version, "top_k": settings.experiment1_top_k},
            selected_context=context,
        )


class HybridWeightedExperiment:
    experiment_id = "experiment_2"
    experiment_name = "Hybrid Retrieval + Weighted Ranking"
    version = "1"

    def __init__(self, retriever: Any | None = None, answer_generator: AnswerGenerator | None = None):
        self.retriever = retriever
        self.answer_generator = answer_generator or AnswerGenerator()

    def run(self, request: ExperimentInput) -> ExperimentExecution:
        if self.retriever is None:
            from app.services.retrieval.hybrid_retriever import HybridRetriever

            self.retriever = HybridRetriever(
                request.db, embedding_service=request.query_embedding_service
            )
        candidate_chunks = None
        if request.reused_ranked_candidates is not None:
            ranked = list(request.reused_ranked_candidates)
            candidate_chunks = [item.chunk for item in ranked]
            retrieval_ms, ranking_ms = 0.0, 0.0
        elif hasattr(self.retriever, "retrieve_detailed"):
            ranked, retrieval_ms, ranking_ms, candidate_chunks = self.retriever.retrieve_detailed(
                request.repository.id, request.question,
                limit=settings.experiment2_candidate_limit,
            )
        elif hasattr(self.retriever, "retrieve_with_timings"):
            ranked, retrieval_ms, ranking_ms = self.retriever.retrieve_with_timings(
                request.repository.id,
                request.question,
                limit=settings.experiment2_candidate_limit,
            )
        else:
            started = perf_counter()
            ranked = self.retriever.retrieve(
                request.repository.id,
                request.question,
                limit=settings.experiment2_candidate_limit,
            )
            retrieval_ms = (perf_counter() - started) * 1000
            ranking_ms = 0.0
        candidate_chunks = candidate_chunks or [item.chunk for item in ranked]
        selection_started = perf_counter()
        context = _select_with_answer_budget(
            request.question, ranked, request.token_budget, request.conversation_context
        )
        selection_ms = (perf_counter() - selection_started) * 1000
        generation_options = {}
        if request.conversation_context:
            generation_options["conversation_context"] = request.conversation_context
        if request.usage_callback:
            generation_options["usage_callback"] = request.usage_callback
        generated = self.answer_generator.generate(
            request.question,
            context,
            assessment=None,  # Hybrid baseline does not run adaptive sufficiency checking.
            retrieval_iterations=1,
            **generation_options,
        )
        return _answer_result(
            experiment_id=self.experiment_id,
            experiment_name=self.experiment_name,
            generated=generated,
            retrieved_ids=list(dict.fromkeys(item.chunk_id for item in candidate_chunks)),
            ranked_ids=[item.chunk.chunk_id for item in ranked],
            ranked_locations=[
                {"chunk_id": str(item.chunk.chunk_id), "file_path": item.chunk.file_path,
                 "start_line": item.chunk.start_line, "end_line": item.chunk.end_line}
                for item in ranked
            ],
            retrieved_locations=[
                {
                    "chunk_id": str(item.chunk_id),
                    "file_path": item.file_path,
                    "start_line": item.start_line,
                    "end_line": item.end_line,
                }
                for item in candidate_chunks
            ],
            retrieval_latency_ms=retrieval_ms,
            ranking_latency_ms=ranking_ms,
            context_selection_latency_ms=selection_ms,
            configuration={
                "version": self.version,
                "rrf_constant": settings.rrf_constant,
                "candidate_limit": settings.experiment2_candidate_limit,
                "ranking_weights": settings.experiment2_ranking_weights,
            },
            selected_context=context,
        )


class CompleteCodePilotExperiment:
    experiment_id = "experiment_3"
    experiment_name = "Complete CodePilot AI"
    version = "1"

    def __init__(self, orchestrator: Any | None = None):
        self.orchestrator = orchestrator

    def run(self, request: ExperimentInput) -> ExperimentExecution:
        if self.orchestrator is None:
            from app.services.query_orchestrator import QueryOrchestrator
            from app.services.retrieval.hybrid_retriever import HybridRetriever

            self.orchestrator = QueryOrchestrator(
                request.db,
                hybrid_retriever=HybridRetriever(
                    request.db, embedding_service=request.query_embedding_service
                ),
            )
        execution_options = {}
        if request.usage_callback:
            execution_options["usage_callback"] = request.usage_callback
        if request.retrieval_query is not None:
            execution_options["retrieval_query_override"] = request.retrieval_query
        if request.reused_ranked_candidates is not None:
            execution_options["initial_ranked_candidates"] = request.reused_ranked_candidates
        response = self.orchestrator.execute(
            request.repository,
            RepositoryQueryRequestCompat(
                question=request.question,
                token_budget=request.token_budget,
                mode="normal",
                ground_truth_chunk_ids=request.ground_truth_chunk_ids,
                conversation_context=request.conversation_context,
            ),
            **execution_options,
        )
        evidence = [EvidenceCitation.model_validate(item.model_dump()) for item in response.evidence]
        return ExperimentExecution(
            experiment_id=self.experiment_id,
            experiment_name=self.experiment_name,
            answer=response.answer,
            root_cause=response.root_cause,
            evidence=evidence,
            suggested_fix=response.suggested_fix,
            confidence=response.confidence,
            evidence_sufficient=response.evidence_sufficient,
            retrieved_chunk_ids=response.retrieved_chunk_ids,
            retrieved_chunk_locations=response.retrieved_chunk_locations,
            ranked_chunk_ids=response.ranked_chunk_ids,
            ranked_chunk_locations=response.ranked_chunk_locations,
            selected_chunk_ids=response.selected_chunk_ids,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            total_tokens=response.total_tokens,
            retrieval_latency_ms=response.retrieval_latency_ms,
            ranking_latency_ms=response.ranking_latency_ms,
            adaptive_latency_ms=response.adaptive_latency_ms,
            context_selection_latency_ms=response.context_selection_latency_ms,
            generation_latency_ms=response.generation_latency_ms,
            total_latency_ms=(
                response.retrieval_latency_ms + response.ranking_latency_ms + response.adaptive_latency_ms
                + response.context_selection_latency_ms + response.generation_latency_ms
            ),
            llm_calls=response.llm_calls,
            retrieval_iterations=response.retrieval_iterations,
            token_usage_estimated=response.token_usage_estimated,
            configuration={"version": self.version, "approach": response.approach},
            cached_input_tokens=response.cached_input_tokens,
            token_accounting=response.token_accounting,
        )


DEFAULT_EXPERIMENTS: tuple[type[ExperimentStrategy], ...] = (
    BaselineTopKExperiment,
    HybridWeightedExperiment,
    CompleteCodePilotExperiment,
)
