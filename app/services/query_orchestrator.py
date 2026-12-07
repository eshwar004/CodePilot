"""End-to-end normal-mode query flow for the complete CodePilot pipeline."""

from __future__ import annotations

from dataclasses import replace
from time import perf_counter
from typing import Any, Callable

from app.core.config import settings
from app.schemas import RepositoryQueryRequest, RepositoryQueryResponse
from app.services.generation.answer_generator import AnswerGenerator, SYSTEM_PROMPT
from app.services.retrieval.adaptive_retrieval import AdaptiveRetrievalService
from app.services.retrieval.context_selector import ContextSelector, estimate_tokens
from app.services.retrieval.schemas import RankedChunk
from app.services.retrieval.dependency_expansion import DependencyExpansionService
from app.services.retrieval.sufficiency_checker import EvidenceSufficiencyChecker


class RepositoryNotReadyError(ValueError):
    """Raised when a repository has not completed indexing."""


class EvaluationModeUnavailableError(ValueError):
    """Raised until the independent evaluation strategies are wired in Phase 15."""


class QueryOrchestrator:
    def __init__(
        self,
        db: Any,
        *,
        hybrid_retriever: Any | None = None,
        dependency_expander: Any | None = None,
        adaptive_retriever: AdaptiveRetrievalService | None = None,
        context_selector: ContextSelector | None = None,
        answer_generator: AnswerGenerator | None = None,
        retrieval_limit: int = 20,
    ):
        self.db = db
        if hybrid_retriever is None:
            from app.services.retrieval.hybrid_retriever import HybridRetriever

            hybrid_retriever = HybridRetriever(db)
        self.hybrid_retriever = hybrid_retriever
        self.dependency_expander = dependency_expander or DependencyExpansionService(db)
        self.adaptive_retriever = adaptive_retriever
        self.context_selector = context_selector
        self.answer_generator = answer_generator or AnswerGenerator()
        self.retrieval_limit = retrieval_limit
        if retrieval_limit < 1:
            raise ValueError("Retrieval limit must be greater than zero.")

    def execute(
        self,
        repository: Any,
        request: RepositoryQueryRequest,
        *,
        usage_callback: Callable[[dict[str, Any]], None] | None = None,
        retrieval_query_override: str | None = None,
        initial_ranked_candidates: list[RankedChunk] | None = None,
    ) -> RepositoryQueryResponse:
        if request.mode == "evaluation":
            raise EvaluationModeUnavailableError(
                "Evaluation mode is implemented with the independent experiment strategies in Phase 15."
            )
        if repository.status != "completed":
            raise RepositoryNotReadyError(
                f"Repository indexing is not complete (status: {repository.status})."
            )

        conversation_context = [
            {"role": message.role, "content": message.content}
            for message in request.conversation_context
        ]
        retrieval_query = (
            retrieval_query_override.strip()
            if retrieval_query_override is not None and retrieval_query_override.strip()
            else "\n".join(
                [*(f"{message['role']}: {message['content']}" for message in conversation_context),
                 f"user: {request.question}"]
            )
        )
        selection_query = (
            request.question if retrieval_query_override is not None else retrieval_query
        )
        ranking_latency_ms = 0.0
        additional_ranking_latency_ms = 0.0
        additional_retrieval_latency_ms = 0.0
        candidate_chunks: dict[Any, Any] = {}

        def retrieve_candidates(query: str, limit: int):
            nonlocal ranking_latency_ms
            detailed_retrieve = getattr(self.hybrid_retriever, "retrieve_detailed", None)
            if callable(detailed_retrieve):
                candidates, retrieval_ms, ranking_ms, raw = detailed_retrieve(
                    repository.id, query, limit=limit
                )
                register_started = perf_counter()
                candidate_chunks.update({item.chunk_id: item for item in raw})
                ranking_ms += (perf_counter() - register_started) * 1000
                ranking_latency_ms += ranking_ms
                return candidates, retrieval_ms, ranking_ms
            timed_retrieve = getattr(self.hybrid_retriever, "retrieve_with_timings", None)
            if callable(timed_retrieve):
                candidates, retrieval_ms, ranking_ms = timed_retrieve(
                    repository.id, query, limit=limit
                )
                register_started = perf_counter()
                candidate_chunks.update({item.chunk.chunk_id: item.chunk for item in candidates})
                ranking_ms += (perf_counter() - register_started) * 1000
                ranking_latency_ms += ranking_ms
                return candidates, retrieval_ms, ranking_ms
            started = perf_counter()
            candidates = self.hybrid_retriever.retrieve(repository.id, query, limit=limit)
            retrieval_ms = (perf_counter() - started) * 1000
            register_started = perf_counter()
            candidate_chunks.update({item.chunk.chunk_id: item.chunk for item in candidates})
            ranking_ms = (perf_counter() - register_started) * 1000
            ranking_latency_ms += ranking_ms
            return candidates, retrieval_ms, ranking_ms

        if initial_ranked_candidates is None:
            initial, initial_retrieval_ms, _initial_ranking_ms = retrieve_candidates(
                retrieval_query, self.retrieval_limit
            )
        else:
            initial = list(initial_ranked_candidates)
            candidate_chunks.update({item.chunk.chunk_id: item.chunk for item in initial})
            initial_retrieval_ms = 0.0
            ranking_latency_ms = 0.0

        # Adaptive retrieval asks for progressively wider ranked windows and filters
        # already-seen evidence. The dependency expander is applied only to new hits.
        def retrieve_additional(query, _assessment, seen):
            nonlocal additional_ranking_latency_ms, additional_retrieval_latency_ms
            next_limit = self.retrieval_limit + len(seen) + 1
            candidates, retrieval_ms, ranking_ms = retrieve_candidates(query, next_limit)
            additional_retrieval_latency_ms += retrieval_ms
            additional_ranking_latency_ms += ranking_ms
            return candidates

        def expand_dependencies(candidates):
            return self.dependency_expander.expand(repository.id, candidates)

        query_overhead = estimate_tokens(retrieval_query) + settings.system_instruction_token_reserve
        adaptive_budget = max(
            1,
            request.token_budget - settings.reserved_output_tokens - query_overhead,
        )
        adaptive = self.adaptive_retriever or AdaptiveRetrievalService(
            EvidenceSufficiencyChecker(),
            token_budget=adaptive_budget,
        )
        adaptive.sufficiency_checker.reset_usage()
        adaptive.sufficiency_checker.usage_callback = usage_callback
        retrieval_started = perf_counter()
        adaptive_result = adaptive.run(
            retrieval_query,
            initial,
            retrieve_additional,
            expand=expand_dependencies,
        )
        adaptive_wall_ms = (perf_counter() - retrieval_started) * 1000
        # Keep retrieval and ranking comparable across all configurations. The
        # adaptive stage is separately measured because only the complete strategy
        # performs sufficiency checks, dependency expansion, and adaptive control.
        retrieval_latency_ms = initial_retrieval_ms + additional_retrieval_latency_ms
        adaptive_latency_ms = max(
            0.0, adaptive_wall_ms - additional_retrieval_latency_ms - additional_ranking_latency_ms
        )

        selector = self.context_selector or ContextSelector(
            token_budget=request.token_budget,
            reserved_output_tokens=settings.reserved_output_tokens,
        )
        # The selector's source text estimate excludes JSON quoting and prompt
        # scaffolding. Retry with a smaller evidence allowance until the exact
        # serialized answer request fits the caller's input budget.
        selection_budget = request.token_budget
        input_ceiling = request.token_budget - settings.reserved_output_tokens
        selection = None
        final_assessment = None
        selection_started = perf_counter()
        for _attempt in range(12):
            candidate_selection = selector.select(
                selection_query,
                adaptive_result.candidates,
                system_instructions=SYSTEM_PROMPT,
                token_budget=selection_budget,
            )
            # Keep the caller's original budget for AnswerGenerator's final guard;
            # selection_budget only limits how much evidence is included.
            candidate_selection = replace(candidate_selection, total_token_budget=request.token_budget)
            selected_ids = {item.chunk.chunk_id for item in candidate_selection.selected}
            retrieved_ids = {item.chunk.chunk_id for item in adaptive_result.candidates}
            if selected_ids == retrieved_ids:
                candidate_assessment = adaptive_result.assessment
            else:
                candidate_assessment = adaptive.sufficiency_checker.assess(
                    request.question, candidate_selection.selected, allow_llm=False
                )
            estimated_prompt_tokens = AnswerGenerator.estimate_prompt_input_tokens(
                request.question,
                candidate_selection,
                candidate_assessment,
                conversation_context=conversation_context,
            )
            selection = candidate_selection
            final_assessment = candidate_assessment
            if estimated_prompt_tokens <= input_ceiling:
                break
            overflow = estimated_prompt_tokens - input_ceiling
            selection_budget -= max(64, overflow + 64)
            if selection_budget <= 0:
                break
        context_selection_latency_ms = (perf_counter() - selection_started) * 1000

        if selection is None or final_assessment is None:
            raise ValueError("Could not prepare a repository answer within the selected token budget.")
        if AnswerGenerator.estimate_prompt_input_tokens(
            request.question, selection, final_assessment,
            conversation_context=conversation_context,
        ) > input_ceiling:
            raise ValueError(
                "The question and answer instructions exceed the selected token budget. "
                "Increase the token budget or shorten the question."
            )
        generation_options = {"retrieval_iterations": adaptive_result.retrieval_iterations}
        if conversation_context:
            generation_options["conversation_context"] = conversation_context
        if usage_callback:
            generation_options["usage_callback"] = usage_callback
        generated = self.answer_generator.generate(
            request.question, selection, final_assessment, **generation_options
        )
        checker = adaptive.sufficiency_checker
        total_input_tokens = generated.input_tokens + checker.input_tokens
        total_output_tokens = generated.output_tokens + checker.output_tokens
        token_accounting = {
            **generated.token_accounting,
            "duplicate_chunks_detected": selection.duplicate_chunks_detected,
            "redundant_code_context_tokens_removed": selection.redundant_tokens_removed,
            "context_candidates_dropped_for_budget": len(selection.dropped_chunk_ids),
            "sufficiency_checker_input_tokens_provider_reported_or_estimated": checker.input_tokens,
            "sufficiency_checker_output_tokens_provider_reported_or_estimated": checker.output_tokens,
            "sufficiency_checker_cached_input_tokens_provider_reported": checker.cached_input_tokens,
            "sufficiency_checker_calls": checker.api_calls,
            "sufficiency_checker_usage_estimated": checker.usage_estimated,
            "sufficiency_checker_model": settings.sufficiency_model,
        }
        generation_latency_ms = generated.generation_latency_ms
        total_latency_ms = (
            retrieval_latency_ms + ranking_latency_ms + adaptive_latency_ms
            + context_selection_latency_ms + generation_latency_ms
        )
        return RepositoryQueryResponse(
            question=request.question,
            answer=generated.answer,
            root_cause=generated.root_cause,
            evidence=[item.model_dump() for item in generated.evidence],
            suggested_fix=generated.suggested_fix,
            confidence=generated.confidence,
            evidence_sufficient=generated.evidence_sufficient,
            uncertainty=generated.uncertainty,
            approach="experiment_3_complete_codepilot",
            repository_id=repository.id,
            repository_commit_sha=repository.commit_sha,
            retrieved_chunk_ids=list(candidate_chunks),
            retrieved_chunk_locations=[
                {
                    "chunk_id": str(item.chunk_id),
                    "file_path": item.file_path,
                    "start_line": item.start_line,
                    "end_line": item.end_line,
                }
                for item in candidate_chunks.values()
            ],
            ranked_chunk_ids=[item.chunk.chunk_id for item in adaptive_result.candidates],
            ranked_chunk_locations=[
                {
                    "chunk_id": str(item.chunk.chunk_id),
                    "file_path": item.chunk.file_path,
                    "start_line": item.chunk.start_line,
                    "end_line": item.chunk.end_line,
                }
                for item in adaptive_result.candidates
            ],
            selected_chunk_ids=generated.selected_chunk_ids,
            retrieval_iterations=adaptive_result.retrieval_iterations,
            retrieval_latency_ms=retrieval_latency_ms,
            ranking_latency_ms=ranking_latency_ms,
            adaptive_latency_ms=adaptive_latency_ms,
            context_selection_latency_ms=context_selection_latency_ms,
            generation_latency_ms=generation_latency_ms,
            total_latency_ms=total_latency_ms,
            llm_calls=generated.llm_calls + checker.api_calls,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            total_tokens=total_input_tokens + total_output_tokens,
            token_usage_estimated=generated.token_usage_estimated or checker.usage_estimated,
            cached_input_tokens=generated.cached_input_tokens + checker.cached_input_tokens,
            token_accounting=token_accounting,
        )
