"""MMR ranking and hierarchy-aware context selection under a prompt token budget."""

from __future__ import annotations

import math
import re
import hashlib
from collections import Counter
from dataclasses import dataclass
from uuid import UUID

from app.core.config import settings

from .schemas import RankedChunk

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|\d+")


def estimate_tokens(text: str) -> int:
    """Estimate tokens deterministically as ceil(UTF-8 bytes / 4), minimum one."""
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def format_candidate(candidate: RankedChunk) -> str:
    """Text counted and passed downstream for each selected evidence item."""
    chunk = candidate.chunk
    metadata = [
        f"File: {chunk.file_path}",
        f"Lines: {chunk.start_line}-{chunk.end_line}",
        f"Type: {chunk.chunk_type}",
    ]
    if chunk.symbol_name:
        metadata.append(f"Symbol: {chunk.symbol_name}")
    if chunk.class_name:
        metadata.append(f"Class: {chunk.class_name}")
    if chunk.module_name:
        metadata.append(f"Module: {chunk.module_name}")
    if candidate.expansion_reason:
        metadata.append(f"Context reason: {candidate.expansion_reason}")
    return "\n".join([*metadata, "Source code:", chunk.source_code])


def _content_vector(candidate: RankedChunk) -> Counter[str]:
    chunk = candidate.chunk
    text = " ".join(
        filter(None, (chunk.symbol_name, chunk.class_name, chunk.module_name, chunk.file_path, chunk.source_code))
    )
    return Counter(token.lower() for token in _TOKEN.findall(text))


def _cosine(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    shared = left.keys() & right.keys()
    dot = sum(left[token] * right[token] for token in shared)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


@dataclass(frozen=True)
class SelectedContext:
    selected: list[RankedChunk]
    estimated_input_tokens: int
    reserved_output_tokens: int
    total_token_budget: int
    evidence_tokens: int
    dropped_chunk_ids: list[UUID]
    duplicate_chunks_detected: int = 0
    redundant_tokens_removed: int = 0


class ContextSelector:
    """Select relevant, diverse evidence while preserving useful hierarchy context.

    MMR relevance uses normalized upstream ranking. Redundancy uses cosine similarity
    over identifier/code term counts because retrieval records do not carry vectors.
    Parent/child context receives a small configurable bonus only when the counterpart
    is in the candidate set or already selected. Unresolved parent links are ignored.
    """

    def __init__(
        self,
        *,
        token_budget: int | None = None,
        reserved_output_tokens: int | None = None,
        system_instruction_reserve: int | None = None,
        mmr_lambda: float | None = None,
        dependency_coverage_weight: float | None = None,
        hierarchy_context_bonus: float | None = None,
    ):
        self.token_budget = settings.query_context_token_budget if token_budget is None else token_budget
        self.reserved_output_tokens = (
            settings.reserved_output_tokens if reserved_output_tokens is None else reserved_output_tokens
        )
        self.system_instruction_reserve = (
            settings.system_instruction_token_reserve
            if system_instruction_reserve is None
            else system_instruction_reserve
        )
        self.mmr_lambda = settings.mmr_lambda if mmr_lambda is None else mmr_lambda
        self.dependency_coverage_weight = (
            settings.dependency_coverage_weight
            if dependency_coverage_weight is None
            else dependency_coverage_weight
        )
        self.hierarchy_context_bonus = (
            settings.hierarchy_context_bonus
            if hierarchy_context_bonus is None
            else hierarchy_context_bonus
        )
        if self.token_budget <= 0 or self.reserved_output_tokens < 0 or self.system_instruction_reserve < 0:
            raise ValueError("Token budget must be positive and token reserves non-negative.")
        if not 0 <= self.mmr_lambda <= 1:
            raise ValueError("MMR lambda must be between zero and one.")

    def _mmr_score(
        self,
        candidate: RankedChunk,
        selected: list[RankedChunk],
        vectors: dict[UUID, Counter[str]],
        max_relevance: float,
        candidate_ids: set[UUID],
        selected_dependency_types: set[str],
    ) -> float:
        relevance = max(0.0, candidate.final_score) / max_relevance if max_relevance > 0 else 0.0
        redundancy = max(
            (_cosine(vectors[candidate.chunk.chunk_id], vectors[item.chunk.chunk_id]) for item in selected),
            default=0.0,
        )
        dependency_type = candidate.expansion_reason
        dependency_coverage = (
            1.0
            if dependency_type and dependency_type not in selected_dependency_types
            else 0.0
        )
        hierarchy_linked = (
            candidate.chunk.parent_chunk_id in {item.chunk.chunk_id for item in selected}
            or candidate.chunk.chunk_id in {item.chunk.parent_chunk_id for item in selected}
            or (candidate.chunk.parent_chunk_id is not None and candidate.chunk.parent_chunk_id in candidate_ids)
        )
        relevance += self.dependency_coverage_weight * dependency_coverage
        relevance += self.hierarchy_context_bonus if hierarchy_linked else 0.0
        return self.mmr_lambda * relevance - (1.0 - self.mmr_lambda) * redundancy

    def select(
        self,
        query: str,
        candidates: list[RankedChunk],
        *,
        system_instructions: str = "",
        token_budget: int | None = None,
        reserved_output_tokens: int | None = None,
    ) -> SelectedContext:
        budget = self.token_budget if token_budget is None else token_budget
        output_reserve = self.reserved_output_tokens if reserved_output_tokens is None else reserved_output_tokens
        if budget <= 0 or output_reserve < 0:
            raise ValueError("Token budget must be positive and output reserve non-negative.")
        system_tokens = (
            estimate_tokens(system_instructions)
            if system_instructions
            else self.system_instruction_reserve
        )
        query_tokens = estimate_tokens(query)
        available_evidence_tokens = budget - output_reserve - system_tokens - query_tokens
        if available_evidence_tokens <= 0:
            return SelectedContext([], system_tokens + query_tokens, output_reserve, budget, 0, [c.chunk.chunk_id for c in candidates])

        # Remove exact duplicate source text within a file; copies in distinct
        # files remain distinct because their paths provide separate evidence.
        unique: dict[UUID, RankedChunk] = {}
        content_keys: dict[tuple[str, str], UUID] = {}
        duplicate_ids: list[UUID] = []
        redundant_tokens_removed = 0
        for candidate in candidates:
            current = unique.get(candidate.chunk.chunk_id)
            if current is not None:
                if candidate.final_score > current.final_score:
                    unique[candidate.chunk.chunk_id] = candidate
                continue
            code = candidate.chunk.source_code.strip()
            key = (candidate.chunk.file_path, hashlib.sha256(code.encode("utf-8")).hexdigest())
            if key in content_keys:
                duplicate_ids.append(candidate.chunk.chunk_id)
                redundant_tokens_removed += estimate_tokens(format_candidate(candidate))
                continue
            unique[candidate.chunk.chunk_id] = candidate
            content_keys[key] = candidate.chunk.chunk_id
        remaining = list(unique.values())
        vectors = {candidate.chunk.chunk_id: _content_vector(candidate) for candidate in remaining}
        candidate_ids = set(unique)
        max_relevance = max((candidate.final_score for candidate in remaining), default=0.0)
        selected: list[RankedChunk] = []
        dropped: list[UUID] = []
        used = 0
        selected_dependency_types: set[str] = set()

        while remaining:
            fitting = [
                candidate for candidate in remaining
                if estimate_tokens(format_candidate(candidate)) <= available_evidence_tokens - used
            ]
            if not fitting:
                break
            best = max(
                fitting,
                key=lambda item: (
                    self._mmr_score(
                        item, selected, vectors, max_relevance, candidate_ids, selected_dependency_types
                    ),
                    item.final_score,
                    str(item.chunk.chunk_id),
                ),
            )
            selected.append(best)
            remaining.remove(best)
            used += estimate_tokens(format_candidate(best))
            if best.expansion_reason:
                selected_dependency_types.add(best.expansion_reason)

        selected_ids = {candidate.chunk.chunk_id for candidate in selected}
        dropped.extend(candidate.chunk.chunk_id for candidate in unique.values() if candidate.chunk.chunk_id not in selected_ids)
        dropped.extend(duplicate_ids)
        estimated_input = system_tokens + query_tokens + used
        return SelectedContext(
            selected=selected,
            estimated_input_tokens=estimated_input,
            reserved_output_tokens=output_reserve,
            total_token_budget=budget,
            evidence_tokens=used,
            dropped_chunk_ids=dropped,
            duplicate_chunks_detected=len(duplicate_ids),
            redundant_tokens_removed=redundant_tokens_removed,
        )
