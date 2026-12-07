"""Isolated three-strategy evaluation with incremental historical persistence."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from app.core.config import settings
from app.schemas import (
    EvaluationQueryResponse,
    ExperimentQueryResult,
    QueryEvidenceResponse,
    RepositoryQueryRequest,
)
from app.services.evaluation.strategies import (
    DEFAULT_EXPERIMENTS,
    ExperimentExecution,
    ExperimentInput,
    ExperimentStrategy,
)
from app.services.evaluation.query_embedding_cache import QueryEmbeddingCache

logger = logging.getLogger(__name__)


class EvaluationRunError(ValueError):
    """Raised when evaluation controls or repository state are invalid."""


class SQLAlchemyEvaluationPersistence:
    """Small persistence adapter that commits each experiment as it completes."""

    def __init__(self, db: Any):
        self.db = db

    def create_run(self, run_id: UUID, repository: Any, request: RepositoryQueryRequest, started_at: datetime, config: dict):
        from models.evaluation import EvaluationRun

        record = EvaluationRun(
            id=run_id,
            repository_id=repository.id,
            repository_commit_sha=repository.commit_sha,
            question=request.question,
            mode="evaluation",
            status="running",
            started_at=started_at,
            configuration_snapshot=config,
            dataset_metadata={
                "question_id": request.evaluation_question_id,
                "expected_answer_facts": request.expected_answer_facts,
                "expected_relevant_chunk_ids": (
                    [str(item) for item in request.ground_truth_chunk_ids]
                    if request.ground_truth_chunk_ids is not None
                    else None
                ),
                "expected_relevant_file_ranges": (
                    [item.model_dump(mode="json") for item in request.expected_relevant_file_ranges]
                    if request.expected_relevant_file_ranges is not None
                    else None
                ),
                "expected_relevant_files": request.expected_relevant_files,
                "reference_answer": request.reference_answer,
                "human_labels_by_experiment": (
                    {key: value.model_dump(mode="json") for key, value in request.human_labels_by_experiment.items()}
                    if request.human_labels_by_experiment else None
                ),
            },
        )
        self.db.add(record)
        self.db.commit()

    def persist_result(self, run_id: UUID, result: ExperimentQueryResult) -> None:
        from models.evaluation import ExperimentResult

        record = ExperimentResult(
            evaluation_run_id=run_id,
            experiment_name=result.experiment_name,
            experiment_version=str(result.configuration.get("version", "1")),
            status=result.status,
            answer=result.answer,
            root_cause=result.root_cause,
            evidence=[item.model_dump(mode="json") for item in result.evidence],
            suggested_fix=result.suggested_fix,
            confidence=result.confidence,
            evidence_sufficient=result.evidence_sufficient,
            retrieved_chunk_ids=[str(item) for item in result.retrieved_chunk_ids],
            retrieved_chunk_locations=result.retrieved_chunk_locations,
            ranked_chunk_ids=[str(item) for item in result.ranked_chunk_ids],
            ranked_chunk_locations=result.ranked_chunk_locations,
            selected_chunk_ids=[str(item) for item in result.selected_chunk_ids],
            retrieval_precision=result.retrieval_precision,
            retrieval_recall=result.retrieval_recall,
            chunk_precision_at_k=result.chunk_precision_at_k,
            chunk_recall_at_k=result.chunk_recall_at_k,
            chunk_f1_at_k=result.chunk_f1_at_k,
            ranked_chunk_precision=result.ranked_chunk_precision,
            ranked_chunk_recall=result.ranked_chunk_recall,
            ranked_chunk_f1=result.ranked_chunk_f1,
            file_precision=result.file_precision,
            file_recall=result.file_recall,
            file_f1=result.file_f1,
            ranked_file_precision=result.ranked_file_precision,
            ranked_file_recall=result.ranked_file_recall,
            ranked_file_f1=result.ranked_file_f1,
            selected_chunk_precision=result.selected_chunk_precision,
            selected_chunk_recall=result.selected_chunk_recall,
            selected_chunk_f1=result.selected_chunk_f1,
            selected_file_precision=result.selected_file_precision,
            selected_file_recall=result.selected_file_recall,
            selected_file_f1=result.selected_file_f1,
            answer_correctness_score=result.answer_correctness_score,
            evidence_grounding_score=result.evidence_grounding_score,
            citation_correctness_score=result.citation_correctness_score,
            appropriate_abstention=result.appropriate_abstention,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            total_tokens=result.total_tokens,
            cached_input_tokens=result.cached_input_tokens,
            token_accounting=result.token_accounting,
            retrieval_latency_ms=result.retrieval_latency_ms,
            ranking_latency_ms=result.ranking_latency_ms,
            adaptive_latency_ms=result.adaptive_latency_ms,
            context_selection_latency_ms=result.context_selection_latency_ms,
            generation_latency_ms=result.generation_latency_ms,
            total_latency_ms=result.total_latency_ms,
            llm_calls=result.llm_calls,
            retrieval_iterations=result.retrieval_iterations,
            estimated_api_cost=result.estimated_api_cost,
            pricing_config_id=result.pricing_config_id,
            error_message=result.error_details,
            configuration_snapshot=result.configuration,
        )
        self.db.add(record)
        self.db.commit()

    def complete_run(self, run_id: UUID, status: str, completed_at: datetime, config: dict) -> None:
        from models.evaluation import EvaluationRun

        record = self.db.get(EvaluationRun, run_id)
        if record is None:
            raise RuntimeError("Evaluation run record disappeared before completion.")
        record.status = status
        record.completed_at = completed_at
        record.configuration_snapshot = config
        self.db.commit()


def _metric_config(token_budget: int, commit_sha: str | None = None) -> dict:
    return {
        "chat_model": settings.answer_model,
        "embedding_model": settings.embedding_model,
        "token_budget": token_budget,
        "index_version": commit_sha,
        "ranking_weights": {
            **settings.experiment2_ranking_weights,
        },
        "reserved_output_tokens": settings.reserved_output_tokens,
        "answer_temperature": settings.answer_temperature,
        "prompt_version": "grounded-answer-v1",
        "pricing_config_id": settings.llm_pricing_config_id,
        "chat_pricing_model": settings.chat_pricing_model,
        "chat_input_cost_per_million_tokens": settings.chat_input_cost_per_million_tokens,
        "chat_output_cost_per_million_tokens": settings.chat_output_cost_per_million_tokens,
        "chat_cached_input_cost_per_million_tokens": settings.chat_cached_input_cost_per_million_tokens,
        "embedding_pricing_model": settings.embedding_pricing_model,
        "embedding_cost_per_million_tokens": settings.embedding_cost_per_million_tokens,
    }


def _prf(predicted: set, relevant: set | None):
    """Return precision, recall and F1; None means no usable ground truth."""
    if not relevant:
        return None, None, None
    overlap = len(predicted & relevant)
    precision = overlap / len(predicted) if predicted else 0.0
    recall = overlap / len(relevant)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def _normalize_repo_path(path: str) -> str:
    parts = [part for part in path.replace("\\", "/").split("/") if part not in ("", ".")]
    # Strip absolute extraction roots, including the repository UUID/name that
    # follows the storage directory (for example /app/repositories/<id>/src/a.py).
    for marker in ("repositories", "repo", "checkout"):
        if marker in parts:
            index = parts.index(marker) + 1
            parts = parts[index:]
            if parts and len(parts[0]) == 36:
                parts = parts[1:]
            break
    return "/".join(parts)


def _file_sets(locations: list[dict], expected_files: list[str] | None, expected_ranges: list[Any] | None):
    actual = {_normalize_repo_path(str(item.get("file_path", ""))) for item in locations}
    actual.discard("")
    expected_values = expected_files or [item.file_path for item in (expected_ranges or [])]
    expected = {_normalize_repo_path(str(path)) for path in expected_values if str(path).strip()}
    expected.discard("")
    # Either side may include a checkout/repository directory prefix. Collapse it
    # only when the suffix match is unique, preserving same-named paths elsewhere.
    canonical = set(expected)
    canonical_actual = set(actual)
    for path in expected:
        suffix_matches = [found for found in actual if found.endswith("/" + path)]
        if len(suffix_matches) == 1:
            canonical_actual.discard(suffix_matches[0])
            canonical_actual.add(path)
        else:
            expected_suffix_matches = [found for found in actual if path.endswith("/" + found)]
            if len(expected_suffix_matches) == 1:
                canonical.discard(path)
                canonical.add(expected_suffix_matches[0])
    return canonical_actual, canonical if canonical else None


def _retrieval_metrics(execution, ground_truth, expected_ranges, expected_files):
    locations = execution.retrieved_chunk_locations
    retrieved_ids = set(execution.retrieved_chunk_ids)
    ranked_ids = set(execution.ranked_chunk_ids)
    selected_ids = set(execution.selected_chunk_ids)
    selected_locations = [
        location for location in execution.ranked_chunk_locations
        if location.get("chunk_id") in {str(value) for value in selected_ids}
    ]
    candidate_chunk = _prf(retrieved_ids, set(ground_truth) if ground_truth else None)
    ranked_chunk = _prf(ranked_ids, set(ground_truth) if ground_truth else None)
    selected_chunk = _prf(selected_ids, set(ground_truth) if ground_truth else None)
    actual_files, expected_file_set = _file_sets(locations, expected_files, expected_ranges)
    ranked_files, _ = _file_sets(execution.ranked_chunk_locations, expected_files, expected_ranges)
    selected_files, _ = _file_sets(selected_locations, expected_files, expected_ranges)
    candidate_file = _prf(actual_files, expected_file_set)
    ranked_file = _prf(ranked_files, expected_file_set)
    selected_file = _prf(selected_files, expected_file_set)
    return candidate_chunk, ranked_chunk, candidate_file, ranked_file, selected_chunk, selected_file


def _success_response(
    execution: ExperimentExecution,
    ground_truth: list[UUID] | None,
    expected_ranges: list[Any] | None,
    expected_files: list[str] | None = None,
    human_labels=None,
) -> ExperimentQueryResult:
    metric_notes: list[str] = []
    candidate_chunk, ranked_chunk, candidate_file, ranked_file, selected_chunk, selected_file = _retrieval_metrics(
        execution, ground_truth, expected_ranges, expected_files
    )
    if ground_truth:
        metric_notes.append("Chunk metrics compare candidate and selected chunk IDs against the supplied relevant chunk IDs.")
    if expected_files or expected_ranges:
        metric_notes.append("File metrics compare unique repository-relative paths; expected ranges identify relevant files only.")
    if not ground_truth and not expected_files and not expected_ranges:
        metric_notes.append("Retrieval metrics are unavailable: supply relevant chunk IDs, file paths, or file ranges.")
    if human_labels:
        metric_notes.append("Answer-quality scores are human-provided dataset labels, not inferred from API success or evidence sufficiency.")
    # These legacy generic fields are chunk-level only. Never substitute file
    # ground truth into them; file scores have their own explicit fields.
    precision, recall = candidate_chunk[0], candidate_chunk[1]
    token_accounting = execution.token_accounting or {}
    cost_models_match = settings.answer_model == settings.chat_pricing_model
    if execution.experiment_id == "experiment_3":
        sufficiency_model = token_accounting.get("sufficiency_checker_model", settings.sufficiency_model)
        cost_models_match = cost_models_match and sufficiency_model == settings.chat_pricing_model
    cost_available = (
        cost_models_match
        and settings.chat_input_cost_per_million_tokens is not None
        and settings.chat_output_cost_per_million_tokens is not None
        and settings.chat_cached_input_cost_per_million_tokens is not None
    )
    estimated_cost = None
    if cost_available and execution.input_tokens is not None and execution.output_tokens is not None:
        cached_tokens = min(execution.cached_input_tokens, execution.input_tokens)
        uncached_tokens = execution.input_tokens - cached_tokens
        estimated_cost = (
            uncached_tokens * settings.chat_input_cost_per_million_tokens
            + cached_tokens * settings.chat_cached_input_cost_per_million_tokens
            + execution.output_tokens * settings.chat_output_cost_per_million_tokens
        ) / 1_000_000
        metric_notes.append("API cost is an estimate using configured model rates and provider-reported aggregate usage where available; shared embeddings are shown once for the run.")
    else:
        metric_notes.append("Answer API cost unavailable: configure rates for the selected chat model.")
    if token_accounting.get("sufficiency_checker_input_tokens_provider_reported_or_estimated", 0):
        metric_notes.append(
            "Complete CodePilot token totals include sufficiency-checker calls; component prompt token counts are estimates unless marked provider-reported."
        )
    return ExperimentQueryResult(
        experiment_id=execution.experiment_id,
        experiment_name=execution.experiment_name,
        status="completed",
        answer=execution.answer,
        root_cause=execution.root_cause,
        # Strategies return generation-layer EvidenceCitation models, while the
        # public evaluation response uses the API-layer QueryEvidenceResponse.
        evidence=[
            QueryEvidenceResponse.model_validate(item.model_dump())
            for item in execution.evidence
        ],
        suggested_fix=execution.suggested_fix,
        confidence=execution.confidence,
        evidence_sufficient=execution.evidence_sufficient,
        retrieved_chunk_ids=execution.retrieved_chunk_ids,
        retrieved_chunk_locations=execution.retrieved_chunk_locations,
        selected_chunk_ids=execution.selected_chunk_ids,
        ranked_chunk_ids=execution.ranked_chunk_ids,
        ranked_chunk_locations=execution.ranked_chunk_locations,
        retrieval_precision=precision,
        retrieval_recall=recall,
        chunk_precision_at_k=candidate_chunk[0],
        chunk_recall_at_k=candidate_chunk[1],
        chunk_f1_at_k=candidate_chunk[2],
        ranked_chunk_precision=ranked_chunk[0],
        ranked_chunk_recall=ranked_chunk[1],
        ranked_chunk_f1=ranked_chunk[2],
        file_precision=candidate_file[0],
        file_recall=candidate_file[1],
        file_f1=candidate_file[2],
        ranked_file_precision=ranked_file[0],
        ranked_file_recall=ranked_file[1],
        ranked_file_f1=ranked_file[2],
        selected_chunk_precision=selected_chunk[0],
        selected_chunk_recall=selected_chunk[1],
        selected_chunk_f1=selected_chunk[2],
        selected_file_precision=selected_file[0],
        selected_file_recall=selected_file[1],
        selected_file_f1=selected_file[2],
        answer_correctness_score=(human_labels.answer_correctness if human_labels else None),
        evidence_grounding_score=(human_labels.evidence_grounding if human_labels else None),
        citation_correctness_score=(human_labels.citation_correctness if human_labels else None),
        appropriate_abstention=(human_labels.appropriate_abstention if human_labels else None),
        input_tokens=execution.input_tokens,
        output_tokens=execution.output_tokens,
        total_tokens=execution.total_tokens,
        retrieval_latency_ms=execution.retrieval_latency_ms,
        ranking_latency_ms=execution.ranking_latency_ms,
        adaptive_latency_ms=execution.adaptive_latency_ms,
        context_selection_latency_ms=execution.context_selection_latency_ms,
        generation_latency_ms=execution.generation_latency_ms,
        total_latency_ms=execution.total_latency_ms,
        llm_calls=execution.llm_calls,
        retrieval_iterations=execution.retrieval_iterations,
        token_usage_estimated=execution.token_usage_estimated,
        cached_input_tokens=execution.cached_input_tokens,
        token_accounting=execution.token_accounting,
        estimated_api_cost=estimated_cost,
        pricing_config_id=settings.llm_pricing_config_id,
        metric_notes=metric_notes,
        configuration=execution.configuration,
    )


class EvaluationOrchestrator:
    def __init__(
        self,
        db: Any,
        *,
        strategies: list[ExperimentStrategy] | None = None,
        persistence: Any | None = None,
        query_embedding_service: Any | None = None,
    ):
        self.db = db
        self.strategies = strategies or [strategy_type() for strategy_type in DEFAULT_EXPERIMENTS]
        self.persistence = persistence or SQLAlchemyEvaluationPersistence(db)
        self.query_embedding_service = query_embedding_service

    def run(self, repository: Any, request: RepositoryQueryRequest) -> EvaluationQueryResponse:
        if request.mode != "evaluation":
            raise EvaluationRunError("EvaluationOrchestrator requires mode='evaluation'.")
        if repository.status != "completed":
            raise EvaluationRunError("Repository indexing must be complete before evaluation.")
        if len(self.strategies) != 3:
            raise EvaluationRunError("Evaluation requires exactly three independent experiment strategies.")

        run_id = uuid4()
        run_started = datetime.now(timezone.utc)
        run_clock = perf_counter()
        query_embedding_service = self.query_embedding_service or QueryEmbeddingCache()
        base_config = _metric_config(request.token_budget, repository.commit_sha)
        self.persistence.create_run(run_id, repository, request, run_started, base_config)
        shared_embedding_latency_ms = 0.0
        prewarm = getattr(query_embedding_service, "embed_query", None)
        if callable(prewarm):
            embedding_started = perf_counter()
            try:
                prewarm(request.question)
            except Exception as exc:
                logger.warning("Shared query-embedding prewarm failed (%s); strategies will report their own retrieval failures.", type(exc).__name__)
                base_config["shared_embedding_prewarm_error"] = type(exc).__name__
            finally:
                shared_embedding_latency_ms = (perf_counter() - embedding_started) * 1000
                base_config["shared_embedding_latency_ms"] = shared_embedding_latency_ms
        experiment_input = ExperimentInput(
            db=self.db,
            repository=repository,
            question=request.question,
            token_budget=request.token_budget,
            ground_truth_chunk_ids=request.ground_truth_chunk_ids,
            query_embedding_service=query_embedding_service,
        )
        results: list[ExperimentQueryResult] = []

        # Deterministic serial order. Each strategy receives the same immutable input
        # and is responsible for creating its own retrieval and selection context.
        for strategy in self.strategies:
            try:
                self._check_repository_snapshot(repository, base_config["index_version"])
                execution = strategy.run(experiment_input)
                self._check_repository_snapshot(repository, base_config["index_version"])
                result = _success_response(
                    execution,
                    request.ground_truth_chunk_ids,
                    request.expected_relevant_file_ranges,
                    request.expected_relevant_files,
                    request.human_labels_by_experiment.get(strategy.experiment_id)
                    if request.human_labels_by_experiment else None,
                )
            except Exception as exc:
                logger.exception(
                    "Evaluation strategy %s failed (%s): %s",
                    strategy.experiment_id,
                    type(exc).__name__,
                    exc,
                )
                try:
                    self.db.rollback()
                except Exception:
                    pass
                result = ExperimentQueryResult(
                    experiment_id=strategy.experiment_id,
                    experiment_name=strategy.experiment_name,
                    status="failed",
                    error_details=(
                        f"{type(exc).__name__}: {str(exc).strip()[:500]}"
                        if isinstance(exc, (ValueError, LookupError))
                        else f"{type(exc).__name__}: strategy failed; see server logs for details."
                    ),
                    configuration={**base_config, "version": getattr(strategy, "version", "1")},
                    metric_notes=["Result metrics are unavailable because the strategy failed."],
                )
            result.configuration = {
                **base_config,
                "experiment_id": result.experiment_id,
                **result.configuration,
            }
            try:
                self.persistence.persist_result(run_id, result)
            except Exception as exc:
                logger.exception(
                    "Could not persist evaluation result for run %s, strategy %s.",
                    run_id,
                    strategy.experiment_id,
                )
                self.db.rollback()
                try:
                    failure_config = {
                        **base_config,
                        "failed_strategy": strategy.experiment_id,
                        "failure_type": type(exc).__name__,
                    }
                    self.persistence.complete_run(
                        run_id, "failed", datetime.now(timezone.utc), failure_config
                    )
                except Exception:
                    logger.exception("Could not mark evaluation run %s failed after persistence error.", run_id)
                    self.db.rollback()
                raise
            results.append(result)

        completed_at = datetime.now(timezone.utc)
        if all(item.status == "completed" for item in results):
            status = "completed"
        elif all(item.status == "failed" for item in results):
            status = "failed"
        else:
            status = "partial"
        completed_config = {
            **base_config,
            "shared_query_embedding_api_calls": query_embedding_service.api_calls,
        }
        comparison = {
            item.experiment_id: {
                "status": item.status,
                "retrieval_precision": item.retrieval_precision,
                "retrieval_recall": item.retrieval_recall,
                "input_tokens": item.input_tokens,
                "output_tokens": item.output_tokens,
                "total_tokens": item.total_tokens,
                "retrieval_latency_ms": item.retrieval_latency_ms,
                "ranking_latency_ms": item.ranking_latency_ms,
                "adaptive_latency_ms": item.adaptive_latency_ms,
                "context_selection_latency_ms": item.context_selection_latency_ms,
                "generation_latency_ms": item.generation_latency_ms,
                "total_latency_ms": item.total_latency_ms,
                "estimated_api_cost": item.estimated_api_cost,
                "cached_input_tokens": item.cached_input_tokens,
                "token_accounting": item.token_accounting,
                "cost_unavailable_reason": (
                    "One or more call models do not match configured pricing or a required rate is missing."
                    if item.estimated_api_cost is None
                    else None
                ),
                "pricing_config_id": item.pricing_config_id,
            }
            for item in results
        }
        embedding_cost_available = (
            query_embedding_service.embedding_model == settings.embedding_pricing_model
            and settings.embedding_cost_per_million_tokens is not None
        )
        shared_embedding_cost = (
            getattr(query_embedding_service, "input_tokens_estimated", 0)
            * settings.embedding_cost_per_million_tokens / 1_000_000
            if embedding_cost_available
            else None
        )
        comparison["shared_query_embedding"] = {
            "model": query_embedding_service.embedding_model,
            "api_calls": query_embedding_service.api_calls,
            "input_tokens_estimated": getattr(query_embedding_service, "input_tokens_estimated", 0),
            "input_tokens_provider_reported": getattr(query_embedding_service, "input_tokens_provider_reported", 0),
            "usage_estimated": getattr(query_embedding_service, "usage_estimated", True),
            "estimated_api_cost": shared_embedding_cost,
            "pricing_config_id": settings.llm_pricing_config_id,
            "cost_unavailable_reason": None if shared_embedding_cost is not None else "Embedding model pricing is not configured.",
        }
        strategy_costs = [item.estimated_api_cost for item in results]
        total_estimated_cost = (
            sum(cost for cost in strategy_costs if cost is not None) + shared_embedding_cost
            if all(cost is not None for cost in strategy_costs) and shared_embedding_cost is not None
            else None
        )
        comparison["total_estimated_api_cost"] = total_estimated_cost
        comparison["shared_embedding_latency_ms"] = shared_embedding_latency_ms
        response = EvaluationQueryResponse(
            evaluation_run_id=run_id,
            repository_id=repository.id,
            repository_commit_sha=repository.commit_sha,
            question=request.question,
            reference_answer=request.reference_answer,
            experiment_results=results,
            comparison_summary=comparison,
            estimated_api_cost=total_estimated_cost,
            shared_embedding_estimated_api_cost=shared_embedding_cost,
            pricing_config_id=settings.llm_pricing_config_id,
            run_started_at=run_started.isoformat(),
            run_completed_at=completed_at.isoformat(),
            total_evaluation_duration_ms=(perf_counter() - run_clock) * 1000,
        )
        # Validate the complete API payload before marking the run complete. This
        # catches response-contract regressions at the lifecycle boundary rather
        # than letting FastAPI turn an already-completed run into a bare HTTP 500.
        try:
            response = EvaluationQueryResponse.model_validate(response.model_dump())
        except Exception:
            logger.exception("Evaluation %s produced an invalid API response payload.", run_id)
            self.persistence.complete_run(run_id, "failed", datetime.now(timezone.utc), completed_config)
            raise
        try:
            self.persistence.complete_run(run_id, status, completed_at, completed_config)
        except Exception:
            logger.exception("Could not mark evaluation run %s as %s.", run_id, status)
            self.db.rollback()
            raise
        return response

    def _check_repository_snapshot(self, repository: Any, expected_commit: str | None) -> None:
        """Reject a strategy if repository indexing changed during evaluation."""
        refresh = getattr(self.db, "refresh", None)
        if refresh is not None:
            refresh(repository)
        if repository.status != "completed" or repository.commit_sha != expected_commit:
            raise RuntimeError("Repository snapshot changed during evaluation.")
