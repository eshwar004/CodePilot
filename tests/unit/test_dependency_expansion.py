from types import SimpleNamespace
from uuid import uuid4

from app.services.retrieval.dependency_expansion import add_semantic_candidates, expand_ranked
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk


def _chunk(chunk_id=None, symbol="work"):
    return SimpleNamespace(
        id=chunk_id or uuid4(),
        source_code=f"def {symbol}(): pass",
        file_path=f"app/{symbol}.py",
        start_line=1,
        end_line=1,
        chunk_type="function",
        symbol_name=symbol,
        class_name=None,
        module_name="app",
        parent_chunk_id=None,
    )


def _seed(chunk):
    retrieved = RetrievedChunk(
        chunk_id=chunk.id,
        score=0.8,
        source_code=chunk.source_code,
        file_path=chunk.file_path,
        start_line=chunk.start_line,
        end_line=chunk.end_line,
        chunk_type=chunk.chunk_type,
        symbol_name=chunk.symbol_name,
        class_name=chunk.class_name,
        module_name=chunk.module_name,
        parent_chunk_id=chunk.parent_chunk_id,
    )
    return RankedChunk(retrieved, 1, 1, 0.03, final_score=0.8)


def test_expansion_follows_caller_and_callee_edges_with_reason_and_depth():
    seed = _chunk(symbol="entry")
    callee = _chunk(symbol="helper")
    caller = _chunk(symbol="handler")
    graph = {
        seed.id: [
            (callee, "function_call", 0.9, "outgoing"),
            (caller, "method_call", 0.8, "incoming"),
        ]
    }

    expanded = expand_ranked([_seed(seed)], lambda node: graph.get(node, []), max_depth=1, max_added=10)
    by_id = {item.chunk.chunk_id: item for item in expanded}

    assert len(expanded) == 3
    assert by_id[callee.id].expansion_reason == "callee"
    assert by_id[callee.id].dependency_depth == 1
    assert by_id[callee.id].expanded_from_chunk_id == seed.id
    assert by_id[caller.id].expansion_reason == "caller"
    assert by_id[callee.id].final_score == 0.8 * 0.9


def test_expansion_stops_cycles_duplicates_depth_and_total_added_limit():
    first = _chunk(symbol="first")
    second = _chunk(symbol="second")
    third = _chunk(symbol="third")
    graph = {
        first.id: [(second, "function_call", 0.9, "outgoing")],
        second.id: [
            (first, "function_call", 0.9, "incoming"),
            (third, "import", 0.7, "outgoing"),
        ],
    }

    one_added = expand_ranked([_seed(first)], lambda node: graph.get(node, []), max_depth=5, max_added=1)
    all_depths = expand_ranked([_seed(first)], lambda node: graph.get(node, []), max_depth=2, max_added=5)

    assert [item.chunk.chunk_id for item in one_added] == [first.id, second.id]
    assert len(all_depths) == 3
    assert all_depths[-1].dependency_depth == 2
    assert all_depths[-1].expansion_reason == "imported_symbol"


def test_expansion_zero_budget_and_invalid_limits():
    seed = _chunk()
    candidate = _seed(seed)
    zero_budget = expand_ranked([candidate], lambda _node: [], max_depth=2, max_added=0)
    assert len(zero_budget) == 1
    assert zero_budget[0] is candidate

    for depth, added in [(-1, 1), (1, -1)]:
        try:
            expand_ranked([_seed(seed)], lambda _node: [], max_depth=depth, max_added=added)
        except ValueError as exc:
            assert "non-negative" in str(exc)
        else:
            raise AssertionError("Expected invalid expansion bounds to fail.")


def test_semantic_discoveries_keep_reason_and_respect_shared_addition_budget():
    seed = _chunk(symbol="entry")
    semantic_one = _chunk(symbol="related_one")
    semantic_two = _chunk(symbol="related_two")
    semantic_candidates = [
        RetrievedChunk(
            chunk_id=item.id, score=0.9 - index * 0.1, source_code=item.source_code,
            file_path=item.file_path, start_line=1, end_line=1, chunk_type="function",
            symbol_name=item.symbol_name, class_name=None, module_name="app", parent_chunk_id=None,
        )
        for index, item in enumerate((semantic_one, semantic_two))
    ]

    seed_candidate = _seed(seed)
    graph_neighbor = _chunk(symbol="static_neighbor")
    graph = {seed.id: [(graph_neighbor, "function_call", 0.8, "outgoing")]}
    expanded = expand_ranked(
        [seed_candidate], lambda node: graph.get(node, []), max_depth=1, max_added=2
    )
    with_semantic = add_semantic_candidates(
        expanded, [seed_candidate], semantic_candidates, max_added=2, max_depth=1
    )

    assert len(with_semantic) == 3
    assert with_semantic[-1].chunk.chunk_id == semantic_one.id
    assert with_semantic[-1].expansion_reason == "semantic_similarity"
    assert with_semantic[-1].feature_scores["semantic_similarity"] == 0.9
    assert with_semantic[-1].expanded_from_chunk_id == seed.id
