"""Common result shape for independent retrieval strategies."""

from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: UUID
    score: float
    source_code: str
    file_path: str
    start_line: int
    end_line: int
    chunk_type: str
    symbol_name: str | None
    class_name: str | None
    module_name: str | None
    parent_chunk_id: UUID | None


@dataclass(frozen=True)
class RankedChunk:
    """A deduplicated candidate with inspectable retrieval ranks and ranking signals."""

    chunk: RetrievedChunk
    keyword_rank: int | None
    semantic_rank: int | None
    rrf_score: float
    feature_scores: dict[str, float] = field(default_factory=dict)
    final_score: float = 0.0
    expansion_reason: str | None = None
    dependency_depth: int = 0
    expanded_from_chunk_id: UUID | None = None


def from_chunk(chunk, score: float) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk.id,
        score=float(score),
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
