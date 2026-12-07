from uuid import uuid4

from app.services.retrieval.ranking_service import HybridRankingService
from app.services.retrieval.rrf_fusion import RRFFusion
from app.services.retrieval.schemas import RetrievedChunk


def _result(chunk_id=None, *, symbol="refresh_token", code="return token", chunk_type="function"):
    return RetrievedChunk(
        chunk_id=chunk_id or uuid4(),
        score=0.0,
        source_code=code,
        file_path="app/auth.py",
        start_line=10,
        end_line=12,
        chunk_type=chunk_type,
        symbol_name=symbol,
        class_name="AuthService",
        module_name="app.auth",
        parent_chunk_id=None,
    )


def test_rrf_fuses_lists_deduplicates_and_preserves_source_ranks():
    shared = _result()
    keyword_only = _result()
    semantic_only = _result()

    fused = RRFFusion(constant=60).fuse(
        [shared, keyword_only, shared],
        [semantic_only, shared],
    )
    by_id = {candidate.chunk.chunk_id: candidate for candidate in fused}

    assert len(fused) == 3
    assert by_id[shared.chunk_id].keyword_rank == 1
    assert by_id[shared.chunk_id].semantic_rank == 2
    assert by_id[shared.chunk_id].rrf_score == 1 / 61 + 1 / 62
    assert by_id[keyword_only.chunk_id].keyword_rank == 2
    assert by_id[keyword_only.chunk_id].semantic_rank is None
    assert by_id[semantic_only.chunk_id].semantic_rank == 1


def test_weighted_ranking_exposes_features_and_boosts_matching_symbol():
    matching = _result(symbol="refreshToken", code="raise Unauthorized")
    less_relevant = _result(symbol="load_config", code="read settings", chunk_type="module")
    fused = RRFFusion().fuse([less_relevant, matching], [less_relevant, matching])

    ranked = HybridRankingService().rank("Why does refreshToken return 401", fused)

    assert ranked[0].chunk.chunk_id == matching.chunk_id
    assert set(ranked[0].feature_scores) == {
        "rrf", "symbol_name_match", "query_relevance", "code_importance"
    }
    assert ranked[0].feature_scores["symbol_name_match"] > ranked[1].feature_scores["symbol_name_match"]
    assert ranked[0].keyword_rank == 2
    assert ranked[0].semantic_rank == 2
    assert ranked[0].final_score > ranked[1].final_score


def test_ranking_empty_candidates_and_weight_validation():
    assert HybridRankingService().rank("question", []) == []
    try:
        HybridRankingService(rrf_weight=0, symbol_match_weight=0, query_relevance_weight=0, code_importance_weight=0)
    except ValueError as exc:
        assert "at least one must be positive" in str(exc)
    else:
        raise AssertionError("Expected invalid all-zero ranking weights to fail.")


def test_rrf_constant_must_be_positive():
    try:
        RRFFusion(constant=0)
    except ValueError as exc:
        assert "greater than zero" in str(exc)
    else:
        raise AssertionError("Expected an invalid RRF constant to fail.")
