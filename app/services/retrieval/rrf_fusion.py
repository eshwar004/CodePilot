"""Reciprocal Rank Fusion for independent keyword and semantic rankings."""

from dataclasses import replace

from app.core.config import settings

from .schemas import RankedChunk, RetrievedChunk


class RRFFusion:
    def __init__(self, constant: int | None = None):
        self.constant = settings.rrf_constant if constant is None else constant
        if self.constant < 1:
            raise ValueError("RRF constant must be greater than zero.")

    @staticmethod
    def _first_ranks(results: list[RetrievedChunk]) -> dict[object, tuple[int, RetrievedChunk]]:
        """Deduplicate a ranked list while retaining its earliest (best) 1-based rank."""
        ranked: dict[object, tuple[int, RetrievedChunk]] = {}
        for rank, result in enumerate(results, start=1):
            ranked.setdefault(result.chunk_id, (rank, result))
        return ranked

    def fuse(
        self,
        keyword_results: list[RetrievedChunk],
        semantic_results: list[RetrievedChunk],
    ) -> list[RankedChunk]:
        keyword = self._first_ranks(keyword_results)
        semantic = self._first_ranks(semantic_results)
        candidates: dict[object, RankedChunk] = {}

        for chunk_id in keyword.keys() | semantic.keys():
            keyword_entry = keyword.get(chunk_id)
            semantic_entry = semantic.get(chunk_id)
            representative = semantic_entry[1] if semantic_entry else keyword_entry[1]
            keyword_rank = keyword_entry[0] if keyword_entry else None
            semantic_rank = semantic_entry[0] if semantic_entry else None
            rrf_score = sum(
                1.0 / (self.constant + rank)
                for rank in (keyword_rank, semantic_rank)
                if rank is not None
            )
            candidates[chunk_id] = RankedChunk(
                chunk=representative,
                keyword_rank=keyword_rank,
                semantic_rank=semantic_rank,
                rrf_score=rrf_score,
                final_score=rrf_score,
            )

        return sorted(candidates.values(), key=lambda item: (-item.rrf_score, str(item.chunk.chunk_id)))
