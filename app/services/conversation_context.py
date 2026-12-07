"""Deterministic, auditable context deduplication and budget allocation."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.core.config import settings
from app.services.retrieval.context_selector import estimate_tokens


_DEPENDENT_FOLLOWUP = re.compile(
    r"\b(it|this|that|they|them|their|same|above|earlier|previous|we|our|us|remember|discussed|decided)\b"
    r"|^(and|but|so|why|how about|what about|tell me more|elaborate|expand on)\b",
    re.IGNORECASE,
)


def is_conversation_dependent(question: str) -> bool:
    return bool(_DEPENDENT_FOLLOWUP.search(question.strip()))


@dataclass(frozen=True)
class ContextPlan:
    messages: list[dict[str, str]]
    before_tokens: int
    after_tokens: int
    tokens_removed: int
    duplicate_messages: int
    dependent_followup: bool
    conversation_budget: int
    repository_budget: int
    utilization: float
    discarded_messages: int
    budget_overflow_events: int

    def as_dict(self) -> dict:
        return {
            "before_tokens": self.before_tokens, "after_tokens": self.after_tokens,
            "tokens_removed": self.tokens_removed, "duplicate_messages": self.duplicate_messages,
            "dependent_followup": self.dependent_followup,
            "conversation_budget": self.conversation_budget, "repository_budget": self.repository_budget,
            "context_utilization": round(self.utilization, 4),
            "discarded_messages": self.discarded_messages,
            "budget_overflow_events": self.budget_overflow_events,
        }


def deduplicate_messages(messages: list[dict[str, str]]) -> tuple[list[dict[str, str]], int, int]:
    """Remove exact duplicate role/content messages, retaining their first occurrence."""
    found: set[str] = set()
    kept = []
    before = sum(estimate_tokens(item.get("content", "")) for item in messages)
    for item in messages:
        role = item.get("role", "assistant")
        content = re.sub(r"\s+", " ", item.get("content", "")).strip()
        digest = hashlib.sha256(f"{role}\0{content}".encode()).hexdigest()
        if digest in found:
            continue
        found.add(digest)
        kept.append(item)
    after = sum(estimate_tokens(item.get("content", "")) for item in kept)
    return kept, len(messages) - len(kept), max(0, before - after)


def allocate_conversation_context(
    question: str, messages: list[dict[str, str]], *, token_budget: int,
    system_reserve: int | None = None, output_reserve: int | None = None,
    deduplicate: bool = True,
) -> ContextPlan:
    """Prioritize recent turns and relevant memory, then leave budget for repository code."""
    if token_budget < 1:
        raise ValueError("token_budget must be positive")
    system_tokens = settings.system_instruction_token_reserve if system_reserve is None else system_reserve
    reserved_output = settings.reserved_output_tokens if output_reserve is None else output_reserve
    deduped, duplicate_count, _duplicate_tokens = (
        deduplicate_messages(messages) if deduplicate else (list(messages), 0, 0)
    )
    before = sum(estimate_tokens(item.get("content", "")) for item in messages)
    available = max(0, token_budget - reserved_output - system_tokens - estimate_tokens(question))
    dependent = is_conversation_dependent(question)
    if re.search(r"\b(clarify|what did i mean|what did we decide|what did i ask|remind me)\b", question, re.I):
        fraction = 0.50
    elif re.search(r"\b(debug|fix|implement|write code|function|file|error|traceback)\b", question, re.I):
        fraction = 0.25
    else:
        fraction = 0.38 if dependent else 0.14
    target = min(available, max(64, int(available * fraction))) if available else 0

    # Separate summary/memory from recent Q&A. Keep summaries first, then the
    # closest matching memory items, then the newest whole-message suffix.
    summaries = [m for m in deduped if m.get("content", "").startswith("[Versioned conversation summary")]
    memories = [m for m in deduped if m.get("content", "").startswith("[Retrieved conversation memory")]
    recent = [m for m in deduped if m not in summaries and m not in memories]
    chosen: list[dict[str, str]] = []
    used = 0

    def include(item):
        nonlocal used
        size = estimate_tokens(item.get("content", ""))
        if size <= max(0, target - used):
            chosen.append(item)
            used += size

    if dependent:
        for item in summaries:
            include(item)
        for item in memories:
            include(item)
    # Keep recent context newest-first while selecting, then restore chronology.
    groups: list[list[dict[str, str]]] = []
    for item in recent:
        if item.get("role") == "user" or not groups:
            groups.append([item])
        elif groups[-1][0].get("role") == "user" and len(groups[-1]) == 1:
            groups[-1].append(item)
        else:
            groups.append([item])
    recent_selected: list[list[dict[str, str]]] = []
    for group in reversed(groups):
        size = sum(estimate_tokens(item.get("content", "")) for item in group)
        if size <= max(0, target - used):
            recent_selected.append(group)
            used += size
    for group in reversed(recent_selected):
        chosen.extend(group)
    positions = {id(item): index for index, item in enumerate(deduped)}
    chosen.sort(key=lambda item: positions[id(item)])
    after = sum(estimate_tokens(item.get("content", "")) for item in chosen)
    removed = max(0, before - after)
    repo_budget = max(0, available - after)
    utilization = (estimate_tokens(question) + after + system_tokens + reserved_output) / token_budget
    return ContextPlan(chosen, before, after, removed, duplicate_count,
                       dependent, target, repo_budget, min(1.0, utilization), len(messages) - len(chosen),
                       int(before > target or available == 0))
