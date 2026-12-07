"""Run and export reproducible one-query evaluation records over a dataset."""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas import EvaluationHumanLabels, EvaluationQueryResponse, GroundTruthFileRange, RepositoryQueryRequest
from app.services.evaluation.orchestrator import EvaluationOrchestrator


class EvaluationDatasetQuestion(BaseModel):
    question_id: str = Field(min_length=1, max_length=128)
    repository_id: UUID
    commit_sha: str = Field(min_length=7, max_length=64)
    question: str = Field(min_length=1)
    expected_relevant_chunk_ids: list[UUID] | None = None
    expected_relevant_file_ranges: list[GroundTruthFileRange] | None = None
    expected_relevant_files: list[str] | None = None
    expected_answer_facts: list[str] = Field(default_factory=list)
    reference_answer: str | None = None
    human_labels_by_experiment: dict[str, EvaluationHumanLabels] | None = None
    category: str | None = None
    difficulty: str | None = None


class DatasetQuestionResult(BaseModel):
    question_id: str
    repository_id: UUID
    commit_sha: str
    status: str
    evaluation: EvaluationQueryResponse | None = None
    error_details: str | None = None


class EvaluationDatasetRunner:
    """Evaluate every dataset row or rerun only selected stable question IDs.

    The injected loader must return the requested repository snapshot. Each successful
    question delegates to EvaluationOrchestrator, which creates a new historical run.
    """

    def __init__(self, db: Any, repository_loader, *, orchestrator_factory=None):
        self.db = db
        self.repository_loader = repository_loader
        self.orchestrator_factory = orchestrator_factory or (lambda: EvaluationOrchestrator(db))

    def run(
        self,
        dataset: list[EvaluationDatasetQuestion],
        *,
        selected_question_ids: set[str] | None = None,
    ) -> list[DatasetQuestionResult]:
        selected = [
            item for item in dataset
            if selected_question_ids is None or item.question_id in selected_question_ids
        ]
        if selected_question_ids is not None:
            found = {item.question_id for item in selected}
            missing = selected_question_ids - found
            if missing:
                raise ValueError(f"Unknown evaluation question IDs: {', '.join(sorted(missing))}")

        results = []
        for item in selected:
            try:
                repository = self.repository_loader(item.repository_id)
                if repository is None:
                    raise ValueError("Repository was not found.")
                if repository.commit_sha != item.commit_sha:
                    raise ValueError("Repository index commit does not match the dataset snapshot.")
                request = RepositoryQueryRequest(
                    question=item.question,
                    mode="evaluation",
                    ground_truth_chunk_ids=item.expected_relevant_chunk_ids,
                    evaluation_question_id=item.question_id,
                    expected_answer_facts=item.expected_answer_facts,
                    expected_relevant_file_ranges=item.expected_relevant_file_ranges,
                    expected_relevant_files=item.expected_relevant_files,
                    reference_answer=item.reference_answer,
                    human_labels_by_experiment=item.human_labels_by_experiment,
                )
                evaluation = self.orchestrator_factory().run(repository, request)
                strategy_statuses = [item.status for item in evaluation.experiment_results]
                question_status = (
                    "completed" if not strategy_statuses or all(status == "completed" for status in strategy_statuses)
                    else "failed" if strategy_statuses and all(status == "failed" for status in strategy_statuses)
                    else "partial"
                )
                results.append(
                    DatasetQuestionResult(
                        question_id=item.question_id,
                        repository_id=item.repository_id,
                        commit_sha=item.commit_sha,
                        status=question_status,
                        evaluation=evaluation,
                    )
                )
            except Exception as exc:
                try:
                    self.db.rollback()
                except Exception:
                    pass
                results.append(
                    DatasetQuestionResult(
                        question_id=item.question_id,
                        repository_id=item.repository_id,
                        commit_sha=item.commit_sha,
                        status="failed",
                        error_details=f"{type(exc).__name__}: question evaluation failed.",
                    )
                )
        return results


def export_dataset_results(results: list[DatasetQuestionResult], path: str | Path) -> None:
    """Export raw dataset results as JSON or a flattened per-experiment CSV."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    suffix = destination.suffix.lower()
    if suffix == ".json":
        destination.write_text(
            json.dumps([item.model_dump(mode="json") for item in results], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return
    if suffix != ".csv":
        raise ValueError("Evaluation results can only be exported as JSON or CSV.")

    fields = [
        "question_id", "repository_id", "commit_sha", "status", "evaluation_run_id",
        "experiment_id", "experiment_name", "experiment_status", "answer", "retrieved_chunk_ids",
        "ranked_chunk_ids", "selected_chunk_ids", "retrieval_precision", "retrieval_recall",
        "chunk_precision_at_k", "chunk_recall_at_k", "chunk_f1_at_k",
        "ranked_chunk_precision", "ranked_chunk_recall", "ranked_chunk_f1",
        "file_precision", "file_recall", "file_f1", "selected_chunk_precision",
        "ranked_file_precision", "ranked_file_recall", "ranked_file_f1",
        "selected_chunk_recall", "selected_chunk_f1", "selected_file_precision",
        "selected_file_recall", "selected_file_f1", "answer_correctness_score",
        "evidence_grounding_score", "citation_correctness_score", "appropriate_abstention",
        "input_tokens", "output_tokens", "total_tokens", "cached_input_tokens", "token_accounting", "retrieval_latency_ms",
        "ranking_latency_ms", "adaptive_latency_ms", "context_selection_latency_ms", "generation_latency_ms",
        "total_latency_ms", "llm_calls", "retrieval_iterations", "estimated_api_cost", "error_details",
    ]
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in results:
            base = {
                "question_id": item.question_id,
                "repository_id": str(item.repository_id),
                "commit_sha": item.commit_sha,
                "status": item.status,
                "error_details": item.error_details,
            }
            evaluation = item.evaluation
            if evaluation is None:
                writer.writerow(base)
                continue
            for experiment in evaluation.experiment_results:
                writer.writerow({
                    **base,
                    "evaluation_run_id": str(evaluation.evaluation_run_id),
                    "experiment_id": experiment.experiment_id,
                    "experiment_name": experiment.experiment_name,
                    "experiment_status": experiment.status,
                    "answer": experiment.answer,
                    "retrieved_chunk_ids": json.dumps([str(value) for value in experiment.retrieved_chunk_ids]),
                    "ranked_chunk_ids": json.dumps([str(value) for value in experiment.ranked_chunk_ids]),
                    "selected_chunk_ids": json.dumps([str(value) for value in experiment.selected_chunk_ids]),
                    "retrieval_precision": experiment.retrieval_precision,
                    "retrieval_recall": experiment.retrieval_recall,
                    **{name: getattr(experiment, name) for name in fields if hasattr(experiment, name)},
                    "input_tokens": experiment.input_tokens,
                    "output_tokens": experiment.output_tokens,
                    "total_tokens": experiment.total_tokens,
                    "cached_input_tokens": experiment.cached_input_tokens,
                    "token_accounting": json.dumps(experiment.token_accounting),
                    "retrieval_latency_ms": experiment.retrieval_latency_ms,
                    "ranking_latency_ms": experiment.ranking_latency_ms,
                    "adaptive_latency_ms": experiment.adaptive_latency_ms,
                    "context_selection_latency_ms": experiment.context_selection_latency_ms,
                    "generation_latency_ms": experiment.generation_latency_ms,
                    "total_latency_ms": experiment.total_latency_ms,
                    "llm_calls": experiment.llm_calls,
                    "retrieval_iterations": experiment.retrieval_iterations,
                    "estimated_api_cost": experiment.estimated_api_cost,
                    "error_details": experiment.error_details,
                })


def aggregate_dataset_metrics(results: list[DatasetQuestionResult]) -> dict:
    """Return per-experiment mean/median/population deviation over available values."""
    metric_names = (
        "retrieval_precision", "retrieval_recall", "chunk_precision_at_k", "chunk_recall_at_k",
        "chunk_f1_at_k", "ranked_chunk_precision", "ranked_chunk_recall", "ranked_chunk_f1",
        "file_precision", "file_recall", "file_f1", "ranked_file_precision", "ranked_file_recall", "ranked_file_f1",
        "selected_chunk_precision", "selected_chunk_recall", "selected_chunk_f1",
        "selected_file_precision", "selected_file_recall", "selected_file_f1",
        "answer_correctness_score", "evidence_grounding_score", "citation_correctness_score",
        "input_tokens", "output_tokens", "total_tokens", "retrieval_latency_ms",
        "ranking_latency_ms", "adaptive_latency_ms", "context_selection_latency_ms", "generation_latency_ms", "total_latency_ms",
    )
    by_experiment: dict[str, list] = {}
    for question_result in results:
        if question_result.evaluation is None:
            continue
        for experiment in question_result.evaluation.experiment_results:
            by_experiment.setdefault(experiment.experiment_id, []).append(experiment)

    summary = {}
    for experiment_id, experiments in by_experiment.items():
        metrics = {}
        for name in metric_names:
            values = [getattr(item, name) for item in experiments if getattr(item, name) is not None]
            metrics[name] = (
                {
                    "count": len(values),
                    "mean": statistics.mean(values),
                    "median": statistics.median(values),
                    "population_stddev": statistics.pstdev(values),
                }
                if values
                else None
            )
        summary[experiment_id] = {
            "completed": sum(item.status == "completed" for item in experiments),
            "failed": sum(item.status == "failed" for item in experiments),
            "skipped": sum(item.status == "skipped" for item in experiments),
            "metrics": metrics,
        }
    return summary
