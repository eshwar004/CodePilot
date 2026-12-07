"""Bounded iterative retrieval guided by structured evidence sufficiency."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.core.config import settings

from .schemas import RankedChunk
from .sufficiency_checker import EvidenceSufficiencyChecker, SufficiencyAssessment

AdditionalRetriever = Callable[[str, SufficiencyAssessment, set], list[RankedChunk]]
Expander = Callable[[list[RankedChunk]], list[RankedChunk]]


@dataclass(frozen=True)
class AdaptiveRetrievalResult:
    candidates: list[RankedChunk]
    assessment: SufficiencyAssessment
    retrieval_iterations: int
    estimated_context_tokens: int
    stop_reason: Literal["sufficient", "max_iterations", "token_budget", "no_new_evidence"]
    sufficiency_llm_calls: int = 0


def estimate_chunk_tokens(candidate: RankedChunk) -> int:
    """Conservative deterministic estimate: one token per four UTF-8 source bytes."""
    return max(1, (len(candidate.chunk.source_code.encode("utf-8")) + 3) // 4)


class AdaptiveRetrievalService:
    def __init__(
        self,
        sufficiency_checker: EvidenceSufficiencyChecker | None = None,
        *,
        max_iterations: int | None = None,
        token_budget: int | None = None,
    ):
        self.sufficiency_checker = sufficiency_checker or EvidenceSufficiencyChecker()
        self.max_iterations = settings.max_retrieval_iterations if max_iterations is None else max_iterations
        self.token_budget = settings.query_context_token_budget if token_budget is None else token_budget
        if self.max_iterations < 1 or self.token_budget < 1:
            raise ValueError("Maximum iterations and token budget must be positive.")

    def run(
        self,
        query: str,
        initial_candidates: list[RankedChunk],
        retrieve_additional: AdditionalRetriever,
        *,
        expand: Expander | None = None,
        token_budget_available: Callable[[], bool] | None = None,
    ) -> AdaptiveRetrievalResult:
        """Recheck evidence and request only missing material, within fixed limits.

        The budget counts source-code bytes using the documented 4-bytes-per-token
        estimate. Oversized candidates are skipped whole; context truncation belongs
        to the later context-selection phase.
        """
        candidates = list(initial_candidates)
        seen = {candidate.chunk.chunk_id for candidate in candidates}
        used_tokens = sum(estimate_chunk_tokens(candidate) for candidate in candidates)
        iterations = 1  # Initial retrieval is iteration one, including an empty result.
        llm_fallback_used = False
        llm_calls = 0

        while True:
            assessment = self.sufficiency_checker.assess(
                query, candidates, allow_llm=not llm_fallback_used
            )
            llm_fallback_used = llm_fallback_used or assessment.assessed_by == "llm"
            if assessment.assessed_by == "llm":
                llm_calls += 1
            if assessment.evidence_state == "sufficient":
                stop_reason = "sufficient"
                break
            if iterations >= self.max_iterations:
                stop_reason = "max_iterations"
                break
            if used_tokens >= self.token_budget or (token_budget_available and not token_budget_available()):
                stop_reason = "token_budget"
                break

            additions = retrieve_additional(query, assessment, seen)
            if expand is not None and additions:
                additions = expand(additions)
            new_candidates = [candidate for candidate in additions if candidate.chunk.chunk_id not in seen]
            if not new_candidates:
                stop_reason = "no_new_evidence"
                break

            budget_left = self.token_budget - used_tokens
            accepted: list[RankedChunk] = []
            for candidate in new_candidates:
                token_cost = estimate_chunk_tokens(candidate)
                if token_cost <= budget_left:
                    accepted.append(candidate)
                    budget_left -= token_cost
            if not accepted:
                stop_reason = "token_budget"
                break
            for candidate in accepted:
                seen.add(candidate.chunk.chunk_id)
                used_tokens += estimate_chunk_tokens(candidate)
            candidates.extend(accepted)
            iterations += 1

        return AdaptiveRetrievalResult(
            candidates=candidates,
            assessment=assessment,
            retrieval_iterations=iterations,
            estimated_context_tokens=used_tokens,
            stop_reason=stop_reason,
            sufficiency_llm_calls=llm_calls,
        )
