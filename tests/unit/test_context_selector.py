from dataclasses import replace
from uuid import uuid4

from app.services.retrieval.context_selector import ContextSelector, estimate_tokens, format_candidate
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk


def _candidate(
    code,
    *,
    symbol,
    score=1.0,
    parent=None,
    reason=None,
    identifier=None,
    chunk_type="function",
):
    chunk = RetrievedChunk(
        chunk_id=identifier or uuid4(), score=score, source_code=code,
        file_path=f"app/{symbol}.py", start_line=1, end_line=10,
        chunk_type=chunk_type, symbol_name=symbol, class_name=None,
        module_name="app", parent_chunk_id=parent,
    )
    return RankedChunk(
        chunk=chunk, keyword_rank=1, semantic_rank=1, rrf_score=0.03,
        final_score=score, expansion_reason=reason,
    )


def test_mmr_uses_code_diversity_to_avoid_redundant_chunks():
    first = _candidate("def refresh(): return token", symbol="refresh", score=1.0)
    near_duplicate = _candidate("def refresh(): return token", symbol="refresh_copy", score=0.95)
    diverse = _candidate("def revoke_session(user_id): delete_session(user_id)", symbol="revoke", score=0.8)
    selector = ContextSelector(
        token_budget=10_000, reserved_output_tokens=0, system_instruction_reserve=0, mmr_lambda=0.5
    )

    result = selector.select("refresh token", [first, near_duplicate, diverse])
    selected_ids = [item.chunk.chunk_id for item in result.selected]

    assert selected_ids[0] == first.chunk.chunk_id
    assert selected_ids[1] == diverse.chunk.chunk_id


def test_context_selection_accounts_for_query_system_metadata_and_output_reserve():
    candidates = [_candidate("x = 1", symbol="tiny", score=1.0)]
    selector = ContextSelector(
        token_budget=100,
        reserved_output_tokens=20,
        system_instruction_reserve=10,
    )
    result = selector.select("short question", candidates)

    assert result.estimated_input_tokens + result.reserved_output_tokens <= result.total_token_budget
    assert result.evidence_tokens == estimate_tokens(format_candidate(candidates[0]))
    assert result.estimated_input_tokens >= estimate_tokens("short question") + 10


def test_selector_skips_oversized_candidates_and_keeps_fitting_smaller_context():
    large = _candidate("x" * 1000, symbol="large", score=1.0)
    small = _candidate("return 1", symbol="small", score=0.8)
    selector = ContextSelector(
        token_budget=80, reserved_output_tokens=10, system_instruction_reserve=5
    )

    result = selector.select("why?", [large, small])

    assert [item.chunk.chunk_id for item in result.selected] == [small.chunk.chunk_id]
    assert large.chunk.chunk_id in result.dropped_chunk_ids
    assert result.estimated_input_tokens + result.reserved_output_tokens <= 80


def test_hierarchy_and_dependency_coverage_are_retained_with_reasons():
    parent_id = uuid4()
    child = _candidate(
        "def authenticate(): return validate()", symbol="authenticate", score=1.0,
        parent=parent_id, reason="callee",
    )
    parent = _candidate(
        "class AuthService:\n    def authenticate(self): ...", symbol="AuthService",
        score=0.7, identifier=parent_id, chunk_type="class",
    )
    caller = _candidate(
        "def handle_login(): authenticate()", symbol="handle_login", score=0.65,
        reason="caller",
    )
    selector = ContextSelector(
        token_budget=10_000, reserved_output_tokens=0, system_instruction_reserve=0,
        mmr_lambda=0.7, hierarchy_context_bonus=0.4, dependency_coverage_weight=0.4,
    )

    result = selector.select("authenticate login", [child, parent, caller])
    selected_ids = {item.chunk.chunk_id for item in result.selected}

    assert child.chunk.chunk_id in selected_ids
    assert parent.chunk.chunk_id in selected_ids
    assert caller.chunk.chunk_id in selected_ids
    assert "Context reason: caller" in format_candidate(caller)


def test_budget_too_small_returns_empty_context_and_reports_dropped_ids():
    candidate = _candidate("return 1", symbol="tiny")
    result = ContextSelector(
        token_budget=5, reserved_output_tokens=2, system_instruction_reserve=2
    ).select("a long question that needs tokens", [candidate])

    assert result.selected == []
    assert result.dropped_chunk_ids == [candidate.chunk.chunk_id]


def test_selector_removes_exact_same_file_code_but_preserves_other_paths():
    first = _candidate("def run(): return 1", symbol="run")
    duplicate = _candidate("def run(): return 1", symbol="run_copy")
    duplicate = replace(duplicate, chunk=replace(duplicate.chunk, file_path=first.chunk.file_path))
    elsewhere = _candidate("def run(): return 1", symbol="run_other")
    selector = ContextSelector(token_budget=10_000, reserved_output_tokens=0,
                               system_instruction_reserve=0, mmr_lambda=1.0)

    result = selector.select("run", [first, duplicate, elsewhere])

    assert result.duplicate_chunks_detected == 1
    assert result.redundant_tokens_removed > 0
    assert duplicate.chunk.chunk_id in result.dropped_chunk_ids
    assert first.chunk.chunk_id in {item.chunk.chunk_id for item in result.selected}
    assert elsewhere.chunk.chunk_id in {item.chunk.chunk_id for item in result.selected}
