"""Run both retrieval strategies, fuse their results, and apply hybrid ranking."""

from time import perf_counter

from sqlalchemy.orm import Session

from .keyword_retriever import KeywordRetriever
from .ranking_service import HybridRankingService
from .rrf_fusion import RRFFusion
from .schemas import RankedChunk
from .semantic_retriever import SemanticRetriever


class HybridRetriever:
    def __init__(
        self,
        db: Session,
        *,
        keyword_retriever: KeywordRetriever | None = None,
        semantic_retriever: SemanticRetriever | None = None,
        embedding_service=None,
        fusion: RRFFusion | None = None,
        ranking: HybridRankingService | None = None,
    ):
        self.keyword_retriever = keyword_retriever or KeywordRetriever(db)
        self.semantic_retriever = semantic_retriever or SemanticRetriever(db, embedding_service)
        self.fusion = fusion or RRFFusion()
        self.ranking = ranking or HybridRankingService()

    def retrieve(self, repository_id, query: str, limit: int = 20) -> list[RankedChunk]:
        results, _retrieval_ms, _ranking_ms = self.retrieve_with_timings(repository_id, query, limit)
        return results

    def retrieve_with_timings(
        self, repository_id, query: str, limit: int = 20
    ) -> tuple[list[RankedChunk], float, float]:
        """Return ranked results and non-overlapping retrieval/ranking timings in ms."""
        ranked, retrieval_ms, ranking_ms, _raw_candidates = self.retrieve_detailed(
            repository_id, query, limit
        )
        return ranked, retrieval_ms, ranking_ms

    def retrieve_detailed(
        self, repository_id, query: str, limit: int = 20
    ) -> tuple[list[RankedChunk], float, float, list]:
        """Also return the deduplicated pre-fusion candidate pool for evaluation."""
        if limit <= 0:
            raise ValueError("Retrieval limit must be greater than zero.")
        if not query.strip():
            return [], 0.0, 0.0, []
        retrieval_started = perf_counter()
        keyword_results = self.keyword_retriever.retrieve(repository_id, query, limit)
        semantic_results = self.semantic_retriever.retrieve(repository_id, query, limit)
        retrieval_ms = (perf_counter() - retrieval_started) * 1000
        ranking_started = perf_counter()
        raw_candidates = {item.chunk_id: item for item in (*keyword_results, *semantic_results)}
        fused = self.fusion.fuse(keyword_results, semantic_results)
        ranked = self.ranking.rank(query, fused)[:limit]
        ranking_ms = (perf_counter() - ranking_started) * 1000
        return ranked, retrieval_ms, ranking_ms, list(raw_candidates.values())
