"""Configurable, inspectable weighted ranking for RRF candidates."""

import re
from dataclasses import replace

from app.core.config import settings

from .schemas import RankedChunk

_IDENTIFIER = re.compile(r"[A-Za-z]+|[0-9]+")
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")
_CODE_IMPORTANCE = {
    "function": 1.0,
    "function_subchunk": 0.85,
    "class": 0.75,
    "module": 0.55,
}


def _tokens(value: str | None) -> set[str]:
    if not value:
        return set()
    split_camel = _CAMEL_BOUNDARY.sub(r"\1 \2", value)
    return {token.lower() for token in _IDENTIFIER.findall(split_camel) if len(token) > 1}


class HybridRankingService:
    """Apply documented weighted signals without hiding their individual values.

    Defaults are configured in `app.core.config`: RRF 0.55, symbol overlap 0.25,
    query-term coverage 0.15, and structural code importance 0.05. RRF scores
    are normalized to the strongest candidate before combining the signals.
    """

    def __init__(
        self,
        *,
        rrf_weight: float | None = None,
        symbol_match_weight: float | None = None,
        query_relevance_weight: float | None = None,
        code_importance_weight: float | None = None,
    ):
        self.weights = {
            "rrf": settings.experiment2_ranking_weights["rrf"] if rrf_weight is None else rrf_weight,
            "symbol_name_match": (
                settings.experiment2_ranking_weights["symbol_name_match"]
                if symbol_match_weight is None
                else symbol_match_weight
            ),
            "query_relevance": (
                settings.experiment2_ranking_weights["query_relevance"]
                if query_relevance_weight is None
                else query_relevance_weight
            ),
            "code_importance": (
                settings.experiment2_ranking_weights["code_importance"]
                if code_importance_weight is None
                else code_importance_weight
            ),
        }
        if any(weight < 0 for weight in self.weights.values()) or not any(self.weights.values()):
            raise ValueError("Ranking weights must be non-negative and at least one must be positive.")

    @staticmethod
    def _symbol_match(query_tokens: set[str], candidate: RankedChunk) -> float:
        name_tokens = _tokens(candidate.chunk.symbol_name) | _tokens(candidate.chunk.class_name)
        return len(query_tokens & name_tokens) / len(query_tokens) if query_tokens else 0.0

    @staticmethod
    def _query_relevance(query_tokens: set[str], candidate: RankedChunk) -> float:
        searchable = " ".join(
            filter(
                None,
                (
                    candidate.chunk.symbol_name,
                    candidate.chunk.class_name,
                    candidate.chunk.module_name,
                    candidate.chunk.file_path,
                    candidate.chunk.source_code,
                ),
            )
        )
        content_tokens = _tokens(searchable)
        return len(query_tokens & content_tokens) / len(query_tokens) if query_tokens else 0.0

    @staticmethod
    def _code_importance(candidate: RankedChunk) -> float:
        return _CODE_IMPORTANCE.get(candidate.chunk.chunk_type, 0.5)

    def rank(self, query: str, candidates: list[RankedChunk]) -> list[RankedChunk]:
        if not candidates:
            return []
        query_tokens = _tokens(query)
        max_rrf = max(candidate.rrf_score for candidate in candidates) or 1.0
        ranked: list[RankedChunk] = []
        for candidate in candidates:
            features = {
                "rrf": candidate.rrf_score / max_rrf,
                "symbol_name_match": self._symbol_match(query_tokens, candidate),
                "query_relevance": self._query_relevance(query_tokens, candidate),
                "code_importance": self._code_importance(candidate),
            }
            final_score = sum(self.weights[name] * value for name, value in features.items())
            ranked.append(
                replace(candidate, feature_scores=features, final_score=final_score)
            )
        return sorted(
            ranked,
            key=lambda item: (-item.final_score, -item.rrf_score, str(item.chunk.chunk_id)),
        )
