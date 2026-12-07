import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

from app.schemas import EvaluationQueryResponse, ExperimentQueryResult, GroundTruthFileRange
from app.services.evaluation.dataset_runner import (
    EvaluationDatasetQuestion,
    EvaluationDatasetRunner,
    DatasetQuestionResult,
    export_dataset_results,
    aggregate_dataset_metrics,
)
from app.services.evaluation.orchestrator import _retrieval_metrics


def _dataset_item(question_id, repo_id, commit_sha="commit-123"):
    return EvaluationDatasetQuestion(
        question_id=question_id,
        repository_id=repo_id,
        commit_sha=commit_sha,
        question=f"Explain {question_id}()",
        expected_relevant_chunk_ids=[uuid4()],
        expected_relevant_files=["src\\service.py"],
        expected_answer_facts=["The function returns a value."],
        reference_answer="It returns a value.",
        category="behavior",
        difficulty="easy",
    )


class FakeRun:
    def __init__(self):
        self.calls = []

    def run(self, repository, request):
        self.calls.append((repository, request))
        return EvaluationQueryResponse(
            evaluation_run_id=uuid4(), repository_id=repository.id,
            repository_commit_sha=repository.commit_sha, question=request.question,
            experiment_results=[], comparison_summary={}, run_started_at="2026-12-06T00:00:00+00:00",
            run_completed_at="2026-12-06T00:00:01+00:00", total_evaluation_duration_ms=1000.0,
        )


def test_dataset_runner_reruns_selected_ids_and_preserves_snapshot_controls():
    repo_id = uuid4()
    repository = SimpleNamespace(id=repo_id, commit_sha="commit-123")
    fake_run = FakeRun()
    runner = EvaluationDatasetRunner(
        db=SimpleNamespace(rollback=lambda: None),
        repository_loader=lambda requested_id: repository if requested_id == repo_id else None,
        orchestrator_factory=lambda: fake_run,
    )
    dataset = [_dataset_item("q-1", repo_id), _dataset_item("q-2", repo_id)]

    results = runner.run(dataset, selected_question_ids={"q-2"})

    assert len(results) == 1
    assert results[0].question_id == "q-2"
    assert results[0].status == "completed"
    assert fake_run.calls[0][1].evaluation_question_id == "q-2"
    assert fake_run.calls[0][1].expected_answer_facts == ["The function returns a value."]
    assert fake_run.calls[0][1].expected_relevant_files == ["src\\service.py"]
    assert fake_run.calls[0][1].reference_answer == "It returns a value."
    assert fake_run.calls[0][1].mode == "evaluation"


def test_dataset_runner_isolates_snapshot_errors_and_exports_json_and_csv():
    repo_id = uuid4()
    correct = SimpleNamespace(id=repo_id, commit_sha="commit-123")
    fake_run = FakeRun()
    dataset = [_dataset_item("good", repo_id), _dataset_item("stale", repo_id, "commit-999")]
    runner = EvaluationDatasetRunner(
        db=SimpleNamespace(rollback=lambda: None),
        repository_loader=lambda _requested_id: correct,
        orchestrator_factory=lambda: fake_run,
    )

    results = runner.run(dataset)

    assert [item.status for item in results] == ["completed", "failed"]
    assert "question evaluation failed" in results[1].error_details
    with TemporaryDirectory() as directory:
        json_path = Path(directory) / "results.json"
        csv_path = Path(directory) / "results.csv"
        export_dataset_results(results, json_path)
        export_dataset_results(results, csv_path)
        assert json.loads(json_path.read_text(encoding="utf-8"))[1]["status"] == "failed"
        with csv_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == 1  # The failed question has no experiment-level records.


def test_dataset_runner_rejects_unknown_selected_question_ids():
    runner = EvaluationDatasetRunner(
        db=SimpleNamespace(rollback=lambda: None),
        repository_loader=lambda _repo_id: None,
        orchestrator_factory=FakeRun,
    )
    try:
        runner.run([], selected_question_ids={"missing"})
    except ValueError as exc:
        assert "Unknown evaluation question IDs" in str(exc)
    else:
        raise AssertionError("Expected unknown dataset question selection to fail.")


def test_file_range_precision_recall_and_aggregate_metrics_on_known_fixture():
    chunk_id = uuid4()
    expected = [GroundTruthFileRange(file_path="app/run.py", start_line=2, end_line=4)]
    metrics = _retrieval_metrics(
        SimpleNamespace(
            retrieved_chunk_ids=[chunk_id], ranked_chunk_ids=[chunk_id], selected_chunk_ids=[chunk_id],
            retrieved_chunk_locations=[{"chunk_id": str(chunk_id), "file_path": "app/run.py", "start_line": 1, "end_line": 3}],
            ranked_chunk_locations=[{"chunk_id": str(chunk_id), "file_path": "app/run.py", "start_line": 1, "end_line": 3}],
        ), None, expected, None,
    )
    assert metrics[3] == (1.0, 1.0, 1.0)

    experiment = ExperimentQueryResult(
        experiment_id="experiment_1", experiment_name="Baseline", status="completed",
        retrieval_precision=0.5, retrieval_recall=1.0, input_tokens=100, output_tokens=20,
        total_tokens=120, retrieval_latency_ms=10.0, generation_latency_ms=20.0,
        total_latency_ms=30.0,
    )
    evaluation = EvaluationQueryResponse(
        evaluation_run_id=uuid4(), repository_id=uuid4(), repository_commit_sha="snapshot",
        question="test", experiment_results=[experiment], comparison_summary={},
        run_started_at="2026-12-06T00:00:00+00:00", run_completed_at="2026-12-06T00:00:01+00:00",
        total_evaluation_duration_ms=1000.0,
    )
    dataset_result = DatasetQuestionResult(
        question_id="known", repository_id=evaluation.repository_id, commit_sha="snapshot",
        status="completed", evaluation=evaluation,
    )
    summary = aggregate_dataset_metrics([dataset_result])
    assert summary["experiment_1"]["metrics"]["total_tokens"]["mean"] == 120
    assert summary["experiment_1"]["metrics"]["total_latency_ms"]["median"] == 30.0
