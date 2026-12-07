from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from pydantic import TypeAdapter
from app.schemas import EvaluationQueryResponse, RepositoryQueryRequest, RepositoryQueryResponse
from app.services.evaluation.orchestrator import EvaluationOrchestrator
from app.services.evaluation.orchestrator import _normalize_repo_path, _prf, _success_response
from app.services.evaluation.strategies import (
    BaselineTopKExperiment,
    CompleteCodePilotExperiment,
    ExperimentExecution,
    ExperimentInput,
    HybridWeightedExperiment,
)
from app.services.generation.schemas import EvidenceCitation, GeneratedAnswer
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk


def _retrieved(symbol="run", score=0.8):
    return RetrievedChunk(
        chunk_id=uuid4(), score=score, source_code="def run():\n    return 1",
        file_path="app/run.py", start_line=1, end_line=2, chunk_type="function",
        symbol_name=symbol, class_name=None, module_name="app.run", parent_chunk_id=None,
    )


class FakeGenerator:
    def __init__(self):
        self.calls = []

    def generate(self, question, context, assessment, *, retrieval_iterations):
        self.calls.append((question, context, assessment, retrieval_iterations))
        candidate = context.selected[0]
        chunk = candidate.chunk
        return GeneratedAnswer(
            answer=f"Answer for {question}", root_cause="Direct implementation behavior.",
            evidence=[EvidenceCitation(
                chunk_id=chunk.chunk_id, file_path=chunk.file_path,
                start_line=chunk.start_line, end_line=chunk.end_line,
                claim="Function returns one.", quote="return 1",
            )],
            suggested_fix=None, confidence="medium", evidence_sufficient=True,
            uncertainty=None, input_tokens=100, output_tokens=20, total_tokens=120,
            token_usage_estimated=False, retrieval_iterations=retrieval_iterations,
            selected_chunk_ids=[chunk.chunk_id], model="fake", generation_latency_ms=3.0,
        )


class FakeRetriever:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def retrieve(self, repository_id, question, limit):
        self.calls.append((repository_id, question, limit))
        return self.result


def test_experiment_strategies_have_distinct_retrieval_contracts():
    repo = SimpleNamespace(id=uuid4(), status="completed", commit_sha="commit-1")
    semantic = FakeRetriever([_retrieved()])
    baseline_generator = FakeGenerator()
    baseline = BaselineTopKExperiment(semantic, baseline_generator).run(
        ExperimentInput(None, repo, "What does run() do?", 5000)
    )
    assert semantic.calls[0][2] >= 1
    assert baseline_generator.calls[0][2] is None
    assert baseline.experiment_id == "experiment_1"

    hybrid_candidate = RankedChunk(
        chunk=_retrieved("hybrid"), keyword_rank=2, semantic_rank=1,
        rrf_score=0.03, final_score=0.95,
    )
    hybrid_retriever = FakeRetriever([hybrid_candidate])
    hybrid_generator = FakeGenerator()
    hybrid = HybridWeightedExperiment(hybrid_retriever, hybrid_generator).run(
        ExperimentInput(None, repo, "What does run() do?", 5000)
    )
    assert hybrid_retriever.calls[0][2] == 20
    assert hybrid_generator.calls[0][2] is None
    assert hybrid.experiment_id == "experiment_2"

    class FakeCompleteOrchestrator:
        def execute(self, repository, request):
            assert request.mode == "normal"
            return RepositoryQueryResponse(
                question=request.question, answer="Complete", root_cause=None,
                evidence=[], suggested_fix=None, confidence="high", evidence_sufficient=True,
                uncertainty=None, approach="experiment_3_complete_codepilot",
                repository_id=repository.id, repository_commit_sha=repository.commit_sha,
                retrieved_chunk_ids=[], selected_chunk_ids=[], retrieval_iterations=1,
                retrieval_latency_ms=1.0, generation_latency_ms=2.0, total_latency_ms=3.0,
                llm_calls=1, input_tokens=10, output_tokens=5, total_tokens=15,
                token_usage_estimated=False,
            )

    complete = CompleteCodePilotExperiment(FakeCompleteOrchestrator()).run(
        ExperimentInput(None, repo, "What does run() do?", 5000)
    )
    assert complete.experiment_id == "experiment_3"


class FakePersistence:
    def __init__(self):
        self.runs = {}
        self.results = []
        self.completed = []

    def create_run(self, run_id, repository, request, started_at, config):
        self.runs[run_id] = {"repository": repository.id, "question": request.question, "config": config}

    def persist_result(self, run_id, result):
        self.results.append((run_id, result))

    def complete_run(self, run_id, status, completed_at, config):
        self.completed.append((run_id, status, completed_at, config))


class FakeQueryEmbeddingService:
    embedding_model = "text-embedding-3-small"
    embedding_dimension = 1536
    api_calls = 1


class FakeStrategy:
    def __init__(self, experiment_id, fail=False):
        self.experiment_id = experiment_id
        self.experiment_name = experiment_id
        self.version = "test-v1"
        self.fail = fail
        self.inputs = []
        self.chunk_id = uuid4()

    def run(self, request):
        self.inputs.append(request)
        if self.fail:
            raise RuntimeError("sensitive raw failure details must not be returned")
        chunk_id = self.chunk_id
        return ExperimentExecution(
            experiment_id=self.experiment_id, experiment_name=self.experiment_name,
            answer="A grounded answer.", root_cause=None, evidence=[], suggested_fix=None,
            confidence="medium", evidence_sufficient=True,
            retrieved_chunk_ids=[chunk_id], retrieved_chunk_locations=[{
                "chunk_id": str(chunk_id), "file_path": "app/run.py", "start_line": 1, "end_line": 2,
            }], ranked_chunk_ids=[chunk_id], ranked_chunk_locations=[{
                "chunk_id": str(chunk_id), "file_path": "app/run.py", "start_line": 1, "end_line": 2,
            }], selected_chunk_ids=[chunk_id],
            input_tokens=20, output_tokens=5, total_tokens=25,
            retrieval_latency_ms=1.0, ranking_latency_ms=0.5,
            context_selection_latency_ms=0.25, generation_latency_ms=2.0, total_latency_ms=3.75,
            llm_calls=1, retrieval_iterations=1, token_usage_estimated=False,
            configuration={"version": self.version},
        )


def test_evaluation_isolates_failures_persists_each_result_and_preserves_history():
    repo = SimpleNamespace(id=uuid4(), status="completed", commit_sha="snapshot-sha")
    strategies = [FakeStrategy("experiment_1"), FakeStrategy("experiment_2", fail=True), FakeStrategy("experiment_3")]
    persistence = FakePersistence()
    embedding_service = FakeQueryEmbeddingService()
    orchestrator = EvaluationOrchestrator(
        db=SimpleNamespace(rollback=lambda: None),
        strategies=strategies,
        persistence=persistence,
        query_embedding_service=embedding_service,
    )
    request = RepositoryQueryRequest(
        question="Why does run() return one?", token_budget=6000,
        mode="evaluation", ground_truth_chunk_ids=[strategies[0].chunk_id],
    )

    first = orchestrator.run(repo, request)
    second = orchestrator.run(repo, request)

    assert first.repository_commit_sha == "snapshot-sha"
    assert [item.status for item in first.experiment_results] == ["completed", "failed", "completed"]
    assert "sensitive raw" not in (first.experiment_results[1].error_details or "")
    assert len(persistence.runs) == 2
    assert len(persistence.results) == 6
    assert first.evaluation_run_id != second.evaluation_run_id
    assert {run_id for run_id, _ in persistence.results} == set(persistence.runs)
    assert all(run_id in persistence.runs for run_id, _, _, _ in persistence.completed)
    assert all(config["shared_query_embedding_api_calls"] == 1 for _, _, _, config in persistence.completed)
    assert len({id(strategy.inputs[-1]) for strategy in strategies}) == 1
    assert strategies[0].inputs[-1].question == strategies[2].inputs[-1].question
    assert strategies[0].inputs[-1].token_budget == strategies[2].inputs[-1].token_budget
    assert first.experiment_results[0].retrieval_precision == 1.0
    assert first.experiment_results[0].retrieval_recall == 1.0
    assert first.experiment_results[0].ranking_latency_ms == 0.5
    assert first.experiment_results[0].context_selection_latency_ms == 0.25
    assert first.experiment_results[0].total_latency_ms == 3.75
    assert (
        first.experiment_results[0].estimated_api_cost is None
        or first.experiment_results[0].estimated_api_cost >= 0
    )
    assert first.comparison_summary["shared_query_embedding"]["api_calls"] == 1
    assert first.comparison_summary["total_estimated_api_cost"] == first.estimated_api_cost


def test_experiment_result_model_accepts_all_ranked_metric_fields():
    from models.evaluation import ExperimentResult

    result = ExperimentResult(
        evaluation_run_id=uuid4(),
        experiment_name="Hybrid Retrieval + Weighted Ranking",
        ranked_chunk_precision=0.5,
        ranked_chunk_recall=0.25,
        ranked_chunk_f1=1 / 3,
        ranked_file_precision=1.0,
        ranked_file_recall=0.5,
        ranked_file_f1=2 / 3,
    )

    assert result.ranked_chunk_precision == 0.5
    assert result.ranked_chunk_recall == 0.25
    assert result.ranked_chunk_f1 == 1 / 3
    assert result.ranked_file_precision == 1.0
    assert result.ranked_file_recall == 0.5
    assert result.ranked_file_f1 == 2 / 3


def test_persistence_error_marks_evaluation_run_failed():
    class FailingPersistence(FakePersistence):
        def persist_result(self, run_id, result):
            raise TypeError("ranked metric column missing")

    strategies = [FakeStrategy(f"experiment_{index}") for index in range(1, 4)]
    persistence = FailingPersistence()
    orchestrator = EvaluationOrchestrator(
        db=SimpleNamespace(rollback=lambda: None),
        strategies=strategies,
        persistence=persistence,
        query_embedding_service=FakeQueryEmbeddingService(),
    )

    import pytest
    with pytest.raises(TypeError, match="ranked metric column missing"):
        orchestrator.run(
            SimpleNamespace(id=uuid4(), status="completed", commit_sha="snapshot-sha"),
            RepositoryQueryRequest(question="How are chunks ranked?", token_budget=6000, mode="evaluation"),
        )

    assert persistence.completed[0][1] == "failed"
    assert persistence.completed[0][3]["failed_strategy"] == "experiment_1"


def test_shared_query_embedding_cache_embeds_once_for_identical_question():
    from app.services.evaluation.query_embedding_cache import QueryEmbeddingCache

    class FakeService:
        embedding_model = "test-model"
        embedding_dimension = 3

        def __init__(self):
            self.calls = []

        def embed_query(self, query):
            self.calls.append(query)
            return [0.1, 0.2, 0.3]

    service = FakeService()
    cache = QueryEmbeddingCache(service)
    assert cache.embed_query("same query") == cache.embed_query("same query")
    assert service.calls == ["same query"]
    assert cache.api_calls == 1


def test_evaluation_warms_shared_embedding_before_any_strategy_timing():
    class WarmEmbedding(FakeQueryEmbeddingService):
        def __init__(self):
            self.warmed = False
            self.api_calls = 0
            self.input_tokens_estimated = 3

        def embed_query(self, query):
            self.warmed = True
            self.api_calls += 1
            return [0.1]

    embedding = WarmEmbedding()

    class WarmCheckingStrategy(FakeStrategy):
        def run(self, request):
            assert request.query_embedding_service.warmed
            return super().run(request)

    repo = SimpleNamespace(id=uuid4(), status="completed", commit_sha="snapshot-sha")
    strategies = [WarmCheckingStrategy(f"experiment_{index}") for index in range(1, 4)]
    persistence = FakePersistence()
    response = EvaluationOrchestrator(
        db=SimpleNamespace(rollback=lambda: None), strategies=strategies,
        persistence=persistence, query_embedding_service=embedding,
    ).run(repo, RepositoryQueryRequest(question="What?", mode="evaluation"))
    assert embedding.api_calls == 1
    assert response.comparison_summary["shared_query_embedding"]["api_calls"] == 1
    assert response.comparison_summary["shared_embedding_latency_ms"] >= 0


def test_metric_helpers_handle_missing_ground_truth_f1_and_repository_path_prefixes():
    assert _prf({"a", "b"}, None) == (None, None, None)
    assert _prf({"a", "b"}, {"a"}) == (0.5, 1.0, 2 / 3)
    assert _normalize_repo_path("/tmp/checkout/CodePilot\\app\\main.py") == "CodePilot/app/main.py"
    from app.services.evaluation.orchestrator import _file_sets
    actual, expected = _file_sets(
        [{"file_path": "app/main.py"}],
        ["/Users/eshwarboora/repositories/CodePilot/app/main.py", "./app\\main.py"],
        None,
    )
    assert actual == expected == {"app/main.py"}


def test_file_metrics_use_unique_normalized_paths_and_do_not_become_chunk_metrics():
    strategy = FakeStrategy("experiment_1")
    execution = strategy.run(ExperimentInput(None, SimpleNamespace(id=uuid4()), "Where?", 6000))
    location = {**execution.retrieved_chunk_locations[0]}
    location["file_path"] = f"/app/repositories/{uuid4()}/app/run.py"
    execution = replace(execution, retrieved_chunk_locations=[location], ranked_chunk_locations=[location])
    response = _success_response(
        execution,
        ground_truth=None,
        expected_ranges=None,
        expected_files=["app/run.py", "app/other.py", "./app\\run.py"],
    )
    assert response.file_precision == 1.0
    assert response.file_recall == 0.5
    assert response.file_f1 == 2 / 3
    assert response.ranked_file_precision == 1.0
    assert response.selected_file_recall == 0.5
    assert response.chunk_precision_at_k is None
    assert response.ranked_chunk_recall is None
    assert response.selected_chunk_f1 is None
    assert response.retrieval_precision is None


def test_zero_file_retrieval_is_distinct_from_unavailable_ground_truth():
    execution = FakeStrategy("experiment_1").run(
        ExperimentInput(None, SimpleNamespace(id=uuid4()), "Where?", 6000)
    )
    execution = replace(
        execution, retrieved_chunk_locations=[], ranked_chunk_locations=[],
        retrieved_chunk_ids=[], ranked_chunk_ids=[], selected_chunk_ids=[],
    )
    response = _success_response(execution, None, None, ["app/run.py"])
    assert response.file_precision == 0.0
    assert response.file_recall == 0.0
    assert response.file_f1 == 0.0


def test_evaluation_response_serializes_through_the_fastapi_union_contract():
    repo = SimpleNamespace(id=uuid4(), status="completed", commit_sha="snapshot-sha")
    strategies = [FakeStrategy(f"experiment_{index}") for index in range(1, 4)]
    for strategy in strategies:
        strategy.chunk_id = strategies[0].chunk_id
    orchestrator = EvaluationOrchestrator(
        db=SimpleNamespace(rollback=lambda: None), strategies=strategies,
        persistence=FakePersistence(), query_embedding_service=FakeQueryEmbeddingService(),
    )
    response = orchestrator.run(
        repo, RepositoryQueryRequest(question="Where?", mode="evaluation", expected_relevant_files=["app/run.py"])
    )
    serialized = TypeAdapter(RepositoryQueryResponse | EvaluationQueryResponse).validate_python(response)
    assert isinstance(serialized, EvaluationQueryResponse)
    assert all(result.file_precision == 1.0 for result in serialized.experiment_results)
    assert all(result.ranking_latency_ms == 0.5 for result in serialized.experiment_results)


def test_cost_uses_cached_input_rate(monkeypatch):
    from app.services.evaluation import orchestrator as evaluation_module

    monkeypatch.setattr(evaluation_module.settings, "answer_model", "priced-model")
    monkeypatch.setattr(evaluation_module.settings, "chat_pricing_model", "priced-model")
    monkeypatch.setattr(evaluation_module.settings, "chat_input_cost_per_million_tokens", 0.15)
    monkeypatch.setattr(evaluation_module.settings, "chat_cached_input_cost_per_million_tokens", 0.075)
    monkeypatch.setattr(evaluation_module.settings, "chat_output_cost_per_million_tokens", 0.60)
    strategy = FakeStrategy("experiment_1")
    execution = replace(
        strategy.run(ExperimentInput(None, SimpleNamespace(id=uuid4()), "Where?", 6000)),
        input_tokens=20, output_tokens=5, cached_input_tokens=10,
    )
    response = _success_response(execution, None, None)
    assert response.estimated_api_cost == 5.25e-6


def test_human_quality_labels_are_kept_separate_from_evidence_sufficiency():
    repo = SimpleNamespace(id=uuid4(), status="completed", commit_sha="snapshot-sha")
    strategies = [FakeStrategy(f"experiment_{index}") for index in range(1, 4)]
    for strategy in strategies:
        strategy.chunk_id = strategies[0].chunk_id
    persistence = FakePersistence()
    orchestrator = EvaluationOrchestrator(
        db=SimpleNamespace(rollback=lambda: None), strategies=strategies,
        persistence=persistence, query_embedding_service=FakeQueryEmbeddingService(),
    )
    from app.schemas import EvaluationHumanLabels
    labels = EvaluationHumanLabels(answer_correctness=0.75, evidence_grounding=0.5,
                                   citation_correctness=1.0, appropriate_abstention=False)
    response = orchestrator.run(repo, RepositoryQueryRequest(
        question="Why?", mode="evaluation", ground_truth_chunk_ids=[strategies[0].chunk_id],
        human_labels_by_experiment={"experiment_1": labels}, reference_answer="Expected answer",
    ))
    first = response.experiment_results[0]
    assert first.answer_correctness_score == 0.75
    assert first.evidence_grounding_score == 0.5
    assert first.citation_correctness_score == 1.0
    assert first.evidence_sufficient is True
    assert first.total_latency_ms == (
        first.retrieval_latency_ms + first.ranking_latency_ms
        + first.context_selection_latency_ms + first.generation_latency_ms
    )
    assert response.reference_answer == "Expected answer"


def test_evaluation_response_converts_generation_citations_to_api_citations():
    strategy = FakeStrategy("experiment_1")
    repository = SimpleNamespace(id=uuid4(), status="completed", commit_sha="sha")
    execution = strategy.run(ExperimentInput(None, repository, "Why?", 6000))
    execution = replace(execution, evidence=[EvidenceCitation(
        chunk_id=strategy.chunk_id, file_path="app/run.py", start_line=1, end_line=2,
        claim="The function returns one.", quote="return 1",
    )])

    result = _success_response(execution, None, None)

    assert result.evidence[0].chunk_id == strategy.chunk_id
    assert result.evidence[0].file_path == "app/run.py"
