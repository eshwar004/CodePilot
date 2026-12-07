"""Branch-scoped semantic retrieval of prior conversation turns.

Memories are conversation context only. They are never returned as repository
citations or treated as source-code evidence.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Callable
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.embedding_service import EmbeddingService
from models.conversation import ConversationMemory

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievedConversationMemory:
    turn_number: int
    content: str
    similarity: float
    source_commit_sha: str | None
    content_truncated: bool = False

    def as_context_message(self) -> dict[str, str]:
        return {
            "role": "assistant",
            "content": (
                f"[Retrieved conversation memory from turn {self.turn_number}; this is conversational context, "
                f"not repository evidence or a source citation]\n{self.content}"
            ),
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "turn_number": self.turn_number,
            "content": self.content,
            "similarity": round(self.similarity, 4),
            "source_commit_sha": self.source_commit_sha,
            "content_truncated": self.content_truncated,
        }


class ConversationMemoryService:
    def __init__(self, embedding_service: Any | None = None):
        self.embedding_service = embedding_service or EmbeddingService()

    @staticmethod
    def build_search_query(question: str, recent_history: list[dict[str, str]]) -> str:
        """Give semantic search a little recent context for short follow-up wording."""
        recent = recent_history[-8:]
        context = "\n".join(
            f"{item.get('role', 'conversation')}: {item.get('content', '')[:1200]}"
            for item in recent if item.get("content")
        )
        return f"Current question: {question.strip()}\nRecent conversation:\n{context}"[:6000]

    @staticmethod
    def has_eligible_memories(
        db: Session, conversation_id: UUID, repository_id: UUID,
        approach: str, before_turn: int, recent_turns: int,
    ) -> bool:
        cutoff = before_turn - recent_turns
        if cutoff <= 1:
            return False
        return bool(db.scalar(select(func.count(ConversationMemory.id)).where(
            ConversationMemory.conversation_id == conversation_id,
            ConversationMemory.repository_id == repository_id,
            ConversationMemory.approach == approach,
            ConversationMemory.source_turn_number < cutoff,
        )))

    def embed_query(
        self, query: str, *, stage: str = "conversation_memory_query_embedding",
        usage_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> list[float]:
        model = self.embedding_service.embedding_model
        event = {"stage": stage, "attempt_number": 1, "status": "started", "model_name": model}
        started = perf_counter()
        if usage_callback:
            usage_callback(event)
        try:
            self.embedding_service.last_input_tokens = None
            vector = self.embedding_service.embed_query(query)
        except Exception as exc:
            if usage_callback:
                usage_callback({**event, "status": "failed", "latency_ms": (perf_counter() - started) * 1000,
                                "error_message": type(exc).__name__})
            raise
        actual = getattr(self.embedding_service, "last_input_tokens", None)
        from app.services.retrieval.context_selector import estimate_tokens
        tokens = actual if isinstance(actual, int) else estimate_tokens(query)
        if usage_callback:
            usage_callback({
                **event, "status": "completed", "input_tokens": tokens, "output_tokens": 0,
                "usage_estimated": not isinstance(actual, int),
                "latency_ms": (perf_counter() - started) * 1000,
            })
        return vector

    @staticmethod
    def retrieve(
        db: Session, *, conversation_id: UUID, repository_id: UUID,
        approach: str, before_turn: int, recent_turns: int,
        query_vector: list[float],
    ) -> list[RetrievedConversationMemory]:
        cutoff = before_turn - recent_turns
        if cutoff <= 1:
            return []
        distance = ConversationMemory.embedding.cosine_distance(query_vector)
        rows = db.execute(
            select(ConversationMemory, distance.label("distance"))
            .where(
                ConversationMemory.conversation_id == conversation_id,
                ConversationMemory.repository_id == repository_id,
                ConversationMemory.approach == approach,
                ConversationMemory.source_turn_number < cutoff,
            )
            .order_by(distance)
            .limit(settings.conversation_memory_top_k)
        ).all()
        memories = []
        for row, raw_distance in rows:
            similarity = 1.0 - float(raw_distance)
            if similarity < settings.conversation_memory_min_similarity:
                continue
            memories.append(RetrievedConversationMemory(
                turn_number=row.source_turn_number,
                content=row.content,
                similarity=similarity,
                source_commit_sha=row.repository_commit_sha,
                content_truncated=bool(row.content_truncated),
            ))
        return memories

    def index_turn(
        self, db: Session, *, conversation_id: UUID, repository_id: UUID,
        approach: str, turn_id: UUID, turn_number: int, question: str,
        answer: str, repository_commit_sha: str | None,
        usage_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> bool:
        full_content = f"User asked: {question.strip()}\nAssistant answered: {answer.strip()}".strip()
        content_truncated = len(full_content) > settings.conversation_memory_max_chars
        if content_truncated:
            marker = "\n[conversation memory excerpt truncated]"
            content = full_content[:settings.conversation_memory_max_chars - len(marker)].rstrip() + marker
        else:
            content = full_content
        if not question.strip() or not answer.strip():
            return False
        # Make retries idempotent even if the response was committed before its memory.
        existing = db.scalar(select(ConversationMemory.id).where(
            ConversationMemory.conversation_id == conversation_id,
            ConversationMemory.approach == approach,
            ConversationMemory.source_turn_id == turn_id,
        ))
        if existing:
            return True
        vector = self.embed_query(
            content, stage="conversation_memory_index_embedding", usage_callback=usage_callback
        )
        db.add(ConversationMemory(
            conversation_id=conversation_id,
            repository_id=repository_id,
            approach=approach,
            source_turn_id=turn_id,
            source_turn_number=turn_number,
            repository_commit_sha=repository_commit_sha,
            content=content,
            embedding=vector,
            embedding_model=self.embedding_service.embedding_model,
            content_truncated=content_truncated,
        ))
        db.flush()
        return True
