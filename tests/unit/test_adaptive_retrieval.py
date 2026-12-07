from uuid import uuid4

from app.services.retrieval.adaptive_retrieval import AdaptiveRetrievalService
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk
from app.services.retrieval.sufficiency_checker import (
    EvidenceSufficiencyChecker,
    SufficiencyAssessment,
)


def _candidate(
    symbol="refreshToken",
    *,
    code="def refreshToken():\n    return 401",
    reason=None,
    file="app/auth.py",
):
    chunk = RetrievedChunk(
        chunk_id=uuid4(), score=0.8, source_code=code, file_path=file,
        start_line=1, end_line=3, chunk_type="function", symbol_name=symbol,
        class_name="AuthService", module_name="app.auth", parent_chunk_id=None,
    )
    return RankedChunk(
        chunk=chunk, keyword_rank=1, semantic_rank=1, rrf_score=0.03,
        final_score=0.8, expansion_reason=reason,
    )


def test_rule_checker_finds_missing_target_and_empty_evidence():
    checker = EvidenceSufficiencyChecker(enable_llm_fallback=False)
    empty = checker.rule_based_check("Why missingThing() fails?", [])
    missing = checker.rule_based_check(
        "Why missingThing() fails?", [_candidate(symbol="otherFunction")]
    )

    assert empty.evidence_state == "insufficient"
    assert missing.evidence_state == "insufficient"
    assert missing.requested_symbols == ["missingThing"]
    assert "missingThing" in missing.missing_information[0]


def test_rule_checker_marks_single_chunk_behavior_question_uncertain():
    assessment = EvidenceSufficiencyChecker(enable_llm_fallback=False).rule_based_check(
        "Why does refreshToken() return 401?", [_candidate()]
    )

    assert assessment.evidence_state == "uncertain"
    assert assessment.evidence_sufficient is None
    assert assessment.requested_symbols == ["refreshToken"]
    assert assessment.missing_information


def test_uncertain_assessment_uses_validated_llm_callback_once():
    calls = []

    def llm_checker(query, evidence, rule_assessment):
        calls.append((query, len(evidence), rule_assessment.evidence_state))
        return {
            "evidence_sufficient": False,
            "confidence": "high",
            "evidence_state": "insufficient",
            "missing_information": ["caller that maps errors"],
            "requested_symbols": ["handle_refresh"],
            "requested_files": ["app/routes.py"],
            "contradictory_evidence": [],
            "rationale": "The evidence does not show the response mapping.",
        }

    checker = EvidenceSufficiencyChecker(llm_checker)
    response = checker.assess("Why refreshToken() returns 401?", [_candidate()])

    assert response.evidence_state == "insufficient"
    assert response.assessed_by == "llm"
    assert response.requested_symbols == ["handle_refresh"]
    assert calls == [("Why refreshToken() returns 401?", 1, "uncertain")]


def test_adaptive_loop_retrieves_missing_dependency_and_stops_when_sufficient():
    initial = _candidate()
    caller = _candidate(
        symbol="handle_refresh",
        code="def handle_refresh():\n    return refreshToken()",
        reason="caller",
        file="app/routes.py",
    )
    calls = []

    def additional(query, assessment, seen):
        calls.append((query, assessment.evidence_state, set(seen)))
        return [caller]

    result = AdaptiveRetrievalService(
        EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=3, token_budget=100
    ).run("Why does refreshToken() return 401?", [initial], additional)

    assert len(result.candidates) == 2
    assert result.retrieval_iterations == 2
    assert result.assessment.evidence_state == "sufficient"
    assert result.stop_reason == "sufficient"
    assert len(calls) == 1
    assert calls[0][1] == "uncertain"
    assert initial.chunk.chunk_id in calls[0][2]


def test_adaptive_loop_respects_iteration_limit_and_deduplicates():
    initial = _candidate(symbol="run")
    additions = [_candidate(symbol="next")]
    calls = []

    def additional(_query, _assessment, _seen):
        calls.append(1)
        return additions

    result = AdaptiveRetrievalService(
        EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=2, token_budget=100
    ).run("Why does missingThing() fail?", [initial], additional)

    assert result.retrieval_iterations == 2
    assert result.stop_reason == "max_iterations"
    assert len(result.candidates) == 2
    assert len(calls) == 1


def test_adaptive_loop_stops_at_token_budget_and_accepts_no_new_chunks():
    initial = _candidate(code="x" * 40)
    fetched = _candidate(symbol="other", code="y" * 40)
    result = AdaptiveRetrievalService(
        EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=3, token_budget=10
    ).run("Why refreshToken() returns 401?", [initial], lambda *_args: [fetched])
    assert result.stop_reason == "token_budget"
    assert len(result.candidates) == 1

    no_progress = AdaptiveRetrievalService(
        EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=3, token_budget=100
    ).run("Why refreshToken() returns 401?", [initial], lambda *_args: [initial])
    assert no_progress.stop_reason == "no_new_evidence"


def test_adaptive_loop_honors_external_budget_signal_and_validates_limits():
    candidate = _candidate()
    result = AdaptiveRetrievalService(
        EvidenceSufficiencyChecker(enable_llm_fallback=False), max_iterations=3, token_budget=100
    ).run(
        "Why refreshToken() returns 401?", [candidate], lambda *_args: [],
        token_budget_available=lambda: False,
    )
    assert result.stop_reason == "token_budget"

    try:
        AdaptiveRetrievalService(max_iterations=0)
    except ValueError as exc:
        assert "must be positive" in str(exc)
    else:
        raise AssertionError("Expected invalid adaptive retrieval limits to fail.")
