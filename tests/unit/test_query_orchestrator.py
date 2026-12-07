from types import SimpleNamespace
from uuid import uuid4

from app.schemas import RepositoryQueryRequest
from app.services.generation.schemas import EvidenceCitation, GeneratedAnswer
from app.services.query_orchestrator import (
    EvaluationModeUnavailableError,
    QueryOrchestrator,
    RepositoryNotReadyError,
)
from app.services.retrieval.adaptive_retrieval import AdaptiveRetrievalService
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk
from app.services.retrieval.sufficiency_checker import EvidenceSufficiencyChecker


def _candidate(symbol, code, *, reason=None):
    chunk = RetrievedChunk(
        chunk_id=uuid4(), score=0.9, source_code=code, file_path=f"app/{symbol}.py",
        start_line=1, end_line=3, chunk_type="function", symbol_name=symbol,
        class_name=None, module_name="app", parent_chunk_id=None,
    )
    return RankedChunk(
        chunk=chunk, keyword_rank=1, semantic_rank=1, rrf_score=0.03,
        final_score=0.9, expansion_reason=reason,
    )


class FakeHybridRetriever:
    def __init__(self, initial, additional):
        self.initial = initial
        self.additional = additional
        self.calls = []

    def retrieve(self, repository_id, query, limit):
        self.calls.append((repository_id, query, limit))
        return self.initial if len(self.calls) == 1 else self.additional


class FakeExpander:
    def expand(self, repository_id, candidates):
        return candidates


class FakeAnswerGenerator:
    def __init__(self):
        self.questions = []

    def generate(self, question, context, assessment, *, retrieval_iterations, **kwargs):
        self.questions.append(question)
        chosen = context.selected[0]
        chunk = chosen.chunk
        return GeneratedAnswer(
            answer="The selected implementation returns an error status.",
            root_cause="The implementation returns the status directly.",
            evidence=[EvidenceCitation(
                chunk_id=chunk.chunk_id, file_path=chunk.file_path,
                start_line=chunk.start_line, end_line=chunk.end_line,
                claim="The function returns an error status.", quote="return 401",
            )],
            suggested_fix="Return the expected success result after validation.",
            confidence="high" if assessment.evidence_state == "sufficient" else "low",
            evidence_sufficient=assessment.evidence_state == "sufficient",
            uncertainty=None if assessment.evidence_state == "sufficient" else assessment.rationale,
            input_tokens=200, output_tokens=40, total_tokens=240, token_usage_estimated=False,
            retrieval_iterations=retrieval_iterations,
            selected_chunk_ids=[item.chunk.chunk_id for item in context.selected],
            model="fake-model", generation_latency_ms=4.0, llm_calls=1,
        )


def test_normal_query_runs_complete_pipeline_and_returns_query_metrics():
    initial = _candidate("refreshToken", "def refreshToken():\n    return 401")
    caller = _candidate("handle_refresh", "def handle_refresh():\n    return refreshToken()", reason="caller")
    repo_id = uuid4()
    repository = SimpleNamespace(id=repo_id, status="completed", commit_sha="abc123")
    hybrid = FakeHybridRetriever([initial], [caller])
    orchestrator = QueryOrchestrator(
        db=None, hybrid_retriever=hybrid, dependency_expander=FakeExpander(),
        adaptive_retriever=AdaptiveRetrievalService(
            EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=3, token_budget=5000
        ),
        answer_generator=FakeAnswerGenerator(), retrieval_limit=5,
    )

    result = orchestrator.execute(
        repository,
        RepositoryQueryRequest(question="Why does refreshToken() return a 401 error?", token_budget=6000),
    )

    assert result.approach == "experiment_3_complete_codepilot"
    assert result.repository_id == repo_id
    assert result.repository_commit_sha == "abc123"
    assert result.retrieval_iterations == 2
    assert set(result.retrieved_chunk_ids) == {initial.chunk.chunk_id, caller.chunk.chunk_id}
    assert result.selected_chunk_ids
    assert result.input_tokens == 200
    assert result.output_tokens == 40
    assert result.total_tokens == 240
    assert result.adaptive_latency_ms >= 0
    assert result.total_latency_ms == (
        result.retrieval_latency_ms + result.ranking_latency_ms
        + result.adaptive_latency_ms + result.context_selection_latency_ms
        + result.generation_latency_ms
    )
    assert result.total_latency_ms >= result.retrieval_latency_ms
    assert len(hybrid.calls) == 2


def test_query_orchestrator_rejects_unindexed_repositories_and_eval_mode():
    orchestrator = QueryOrchestrator(
        db=None,
        hybrid_retriever=FakeHybridRetriever([], []),
        dependency_expander=FakeExpander(),
        adaptive_retriever=AdaptiveRetrievalService(
            EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=3, token_budget=5000
        ),
        answer_generator=FakeAnswerGenerator(),
    )
    repo = SimpleNamespace(id=uuid4(), status="processing", commit_sha=None)
    request = RepositoryQueryRequest(question="Explain the code")
    try:
        orchestrator.execute(repo, request)
    except RepositoryNotReadyError as exc:
        assert "not complete" in str(exc)
    else:
        raise AssertionError("Expected unindexed repository to be rejected.")

    repo.status = "completed"
    request.mode = "evaluation"
    try:
        orchestrator.execute(repo, request)
    except EvaluationModeUnavailableError as exc:
        assert "Phase 15" in str(exc)
    else:
        raise AssertionError("Expected evaluation mode to be deferred to its dedicated phase.")


def test_retrieval_override_does_not_replace_original_answer_question():
    candidate = _candidate("rank_candidates", "def rank_candidates():\n    return score")
    repository = SimpleNamespace(id=uuid4(), status="completed", commit_sha="abc123")
    hybrid = FakeHybridRetriever([candidate], [])
    generator = FakeAnswerGenerator()
    orchestrator = QueryOrchestrator(
        db=None, hybrid_retriever=hybrid, dependency_expander=FakeExpander(),
        adaptive_retriever=AdaptiveRetrievalService(
            EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=1, token_budget=5000
        ),
        answer_generator=generator, retrieval_limit=5,
    )

    orchestrator.execute(
        repository,
        RepositoryQueryRequest(
            question="Can we optimize it?",
            conversation_context=[{"role": "assistant", "content": "The ranking service scores candidates."}],
        ),
        retrieval_query_override="How does the ranking service score candidates?",
    )

    assert hybrid.calls[0][1] == "How does the ranking service score candidates?"
    assert generator.questions == ["Can we optimize it?"]
