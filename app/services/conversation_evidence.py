"""Commit-safe reuse of retrieval results for exact repeated standalone queries."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.retrieval.schemas import RankedChunk, from_chunk
from models.chunk import CodeChunk
from models.conversation import ConversationMessage, ConversationThread, ConversationTurn


def normalize_query(value: str) -> str:
    return " ".join(value.casefold().split())


@dataclass(frozen=True)
class EvidenceReuse:
    status: str
    ranked_candidates: list[RankedChunk]
    chunk_ids: list[UUID]
    latency_ms: float
    source_turn_number: int | None = None
    reason: str | None = None


def lookup_reusable_evidence(
    db: Session, *, conversation_id: UUID, approach: str, before_turn: int,
    retrieval_query: str, repository_id: UUID, repository_commit_sha: str | None,
) -> EvidenceReuse:
    started = perf_counter()
    rows = db.execute(
        select(ConversationTurn, ConversationMessage)
        .join(ConversationMessage, ConversationMessage.turn_id == ConversationTurn.id)
        .join(ConversationThread, ConversationThread.id == ConversationMessage.thread_id)
        .where(
            ConversationTurn.conversation_id == conversation_id,
            ConversationTurn.turn_number < before_turn,
            ConversationMessage.role == "assistant",
            ConversationMessage.status == "completed",
            ConversationThread.approach == approach,
        )
        .order_by(ConversationTurn.turn_number.desc())
    ).all()
    target = normalize_query(retrieval_query)
    for turn, message in rows:
        snapshot = message.configuration_snapshot or {}
        if normalize_query(snapshot.get("retrieval_query") or turn.question) != target:
            continue
        old_commit = snapshot.get("repository_commit_sha")
        if old_commit != repository_commit_sha:
            return EvidenceReuse("miss_stale_commit", [], [], (perf_counter() - started) * 1000,
                                 turn.turn_number, "repository commit changed")
        ids = [UUID(str(item)) for item in (message.ranked_chunk_ids or [])]
        if not ids:
            return EvidenceReuse("miss_empty_rank", [], [], (perf_counter() - started) * 1000,
                                 turn.turn_number, "previous result has no ranked chunk IDs")
        chunks = db.scalars(select(CodeChunk).where(
            CodeChunk.repository_id == repository_id, CodeChunk.id.in_(ids),
        )).all()
        by_id = {chunk.id: chunk for chunk in chunks}
        # Reject the whole cache entry if any reference disappeared. Partial
        # reuse could silently bias the former ranking toward surviving files.
        if len(by_id) != len(set(ids)):
            return EvidenceReuse("miss_missing_chunks", [], [], (perf_counter() - started) * 1000,
                                 turn.turn_number, "one or more cached chunks are no longer indexed")
        ranked = []
        for index, chunk_id in enumerate(ids, start=1):
            retrieved = from_chunk(by_id[chunk_id], 1.0 / index)
            ranked.append(RankedChunk(
                chunk=retrieved, keyword_rank=None, semantic_rank=index,
                rrf_score=0.0, final_score=1.0 / index,
            ))
        return EvidenceReuse("hit", ranked, ids, (perf_counter() - started) * 1000,
                             turn.turn_number, "exact query, same commit, all chunk IDs still active")
    return EvidenceReuse("miss", [], [], (perf_counter() - started) * 1000,
                         reason="no exact prior retrieval in this conversation branch")
