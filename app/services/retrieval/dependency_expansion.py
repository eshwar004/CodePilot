"""Bounded static dependency expansion over indexed dependency edges."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

from app.core.config import settings
from .schemas import RankedChunk, RetrievedChunk, from_chunk

NeighborLoader = Callable[[UUID], list[tuple[object, str, float | None, str]]]


def _edge_reason(dependency_type: str, direction: str) -> str:
    if direction == "outgoing":
        if dependency_type in {"function_call", "method_call"}:
            return "callee"
        if dependency_type == "import":
            return "imported_symbol"
        return f"dependency:{dependency_type}"
    if dependency_type in {"function_call", "method_call"}:
        return "caller"
    if dependency_type == "import":
        return "importer"
    return f"referenced_by:{dependency_type}"


def expand_ranked(
    seeds: list[RankedChunk],
    load_neighbors: NeighborLoader,
    *,
    max_depth: int,
    max_added: int,
) -> list[RankedChunk]:
    """Pure bounded BFS used by the database service and unit tests."""
    if max_depth < 0 or max_added < 0:
        raise ValueError("Expansion depth and chunk limit must be non-negative.")
    results = list(seeds)
    visited = {candidate.chunk.chunk_id for candidate in seeds}
    frontier = [(candidate, candidate.chunk.chunk_id) for candidate in seeds]
    added = 0

    for depth in range(1, max_depth + 1):
        next_frontier: list[tuple[RankedChunk, UUID]] = []
        for parent, current_id in frontier:
            neighbors = load_neighbors(current_id)
            neighbors.sort(key=lambda item: (-float(item[2] or 0.0), item[1], str(item[0].id), item[3]))
            for chunk, dependency_type, confidence, direction in neighbors:
                if chunk.id in visited:
                    continue
                if added >= max_added:
                    return results
                visited.add(chunk.id)
                added += 1
                strength = float(confidence) if confidence is not None else 0.5
                decay = 0.7 ** (depth - 1)
                retrieved = from_chunk(chunk, parent.final_score * strength * decay)
                expanded = RankedChunk(
                    chunk=retrieved,
                    keyword_rank=None,
                    semantic_rank=None,
                    rrf_score=0.0,
                    feature_scores={"dependency_strength": strength},
                    final_score=parent.final_score * strength * decay,
                    expansion_reason=_edge_reason(dependency_type, direction),
                    dependency_depth=depth,
                    expanded_from_chunk_id=current_id,
                )
                results.append(expanded)
                next_frontier.append((expanded, chunk.id))
        frontier = next_frontier
        if not frontier or added >= max_added:
            break
    return results


def add_semantic_candidates(
    expanded: list[RankedChunk],
    seeds: list[RankedChunk],
    semantic_candidates: list[RetrievedChunk],
    *,
    max_added: int,
    max_depth: int,
) -> list[RankedChunk]:
    """Merge semantically similar results into available expansion slots."""
    if not seeds or not semantic_candidates or max_depth == 0:
        return expanded
    seen = {candidate.chunk.chunk_id for candidate in expanded}
    remaining = max_added - (len(expanded) - len(seeds))
    if remaining <= 0:
        return expanded
    parent = seeds[0]
    for candidate in semantic_candidates:
        if candidate.chunk_id in seen:
            continue
        seen.add(candidate.chunk_id)
        score = max(0.0, min(1.0, candidate.score))
        expanded.append(
            RankedChunk(
                chunk=candidate,
                keyword_rank=None,
                semantic_rank=None,
                rrf_score=0.0,
                feature_scores={"semantic_similarity": score},
                final_score=parent.final_score * score,
                expansion_reason="semantic_similarity",
                dependency_depth=1,
                expanded_from_chunk_id=parent.chunk.chunk_id,
            )
        )
        remaining -= 1
        if remaining == 0:
            break
    return expanded


class DependencyExpansionService:
    def __init__(self, db, *, max_depth: int | None = None, max_added: int | None = None):
        self.db = db
        self.max_depth = settings.max_dependency_depth if max_depth is None else max_depth
        self.max_added = settings.max_dependency_chunks if max_added is None else max_added
        if self.max_depth < 0 or self.max_added < 0:
            raise ValueError("Expansion depth and chunk limit must be non-negative.")

    def _load_neighbors(self, chunk_id: UUID, repository_id: UUID):
        from sqlalchemy import select

        from models.chunk import CodeChunk
        from models.dependency import Dependency

        outgoing = (
            select(Dependency, CodeChunk)
            .join(CodeChunk, CodeChunk.id == Dependency.target_chunk_id)
            .where(
                Dependency.source_chunk_id == chunk_id,
                Dependency.resolution_status == "resolved",
                CodeChunk.repository_id == repository_id,
            )
        )
        incoming = (
            select(Dependency, CodeChunk)
            .join(CodeChunk, CodeChunk.id == Dependency.source_chunk_id)
            .where(
                Dependency.target_chunk_id == chunk_id,
                Dependency.resolution_status == "resolved",
                CodeChunk.repository_id == repository_id,
            )
        )
        neighbors = []
        for edge, chunk in self.db.execute(outgoing).all():
            neighbors.append((chunk, edge.dependency_type, edge.confidence, "outgoing"))
        for edge, chunk in self.db.execute(incoming).all():
            neighbors.append((chunk, edge.dependency_type, edge.confidence, "incoming"))
        return neighbors

    def expand(
        self,
        repository_id: UUID,
        seeds: list[RankedChunk],
        *,
        semantic_candidates: list[RetrievedChunk] | None = None,
    ) -> list[RankedChunk]:
        """Add resolved graph neighbors and optional semantic discoveries with reasons.

        `semantic_candidates` can be populated by the existing semantic retriever
        using the same repository scope and query, avoiding a second embedding call.
        """
        if not seeds or self.max_added == 0:
            return list(seeds)
        expanded = expand_ranked(
            seeds,
            lambda chunk_id: self._load_neighbors(chunk_id, repository_id),
            max_depth=self.max_depth,
            max_added=self.max_added,
        )
        return add_semantic_candidates(
            expanded,
            seeds,
            semantic_candidates or [],
            max_added=self.max_added,
            max_depth=self.max_depth,
        )
