"""Persistent conversational execution for the three repository approaches."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas import (
    ConversationApproachResult,
    ConversationCreateRequest,
    ConversationMetricsResponse,
    ConversationQueryRewrite,
    ConversationRenameRequest,
    ConversationResponse,
    ConversationSummaryResponse,
    ConversationTurnRequest,
    ConversationTurnResponse,
    RepositoryQueryRequest,
)
from app.services.conversation_query_rewriter import ConversationQueryRewriter
from app.services.conversation_memory import ConversationMemoryService
from app.services.conversation_summarizer import ConversationSummarizer
from app.services.conversation_context import allocate_conversation_context, is_conversation_dependent
from app.services.conversation_evidence import lookup_reusable_evidence
from app.services.pricing import estimated_api_cost
from app.services.evaluation.query_embedding_cache import QueryEmbeddingCache
from app.services.evaluation.strategies import (
    BaselineTopKExperiment,
    CompleteCodePilotExperiment,
    ExperimentInput,
    HybridWeightedExperiment,
)
from app.services.retrieval.context_selector import estimate_tokens
from models.conversation import (
    Conversation,
    ConversationMessage,
    ConversationThread,
    ConversationTurn,
    ConversationUsageRecord,
)
from models.repository import Repository


APPROACHES = {
    "experiment_1": "Traditional Conversational RAG",
    "experiment_2": "Hybrid Conversational RAG",
    "experiment_3": "Complete CodePilot Conversational AI",
}
logger = logging.getLogger(__name__)
_INLINE_CHUNK_CITATIONS = re.compile(
    r"\s*\(?\s*(?:(?:evidence|citation)\s+from\s+)?chunk\s+IDs?\s*:?[ \t]*"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"(?:\s*,\s*[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})*\s*\)?",
    re.IGNORECASE,
)


class ConversationNotFoundError(LookupError):
    pass


class ConversationBusyError(ValueError):
    pass


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _aware(value: datetime | None) -> datetime:
    return value or datetime.now(timezone.utc)


def _cost(model: str | None, stage: str, input_tokens: int | None,
          cached_tokens: int | None, output_tokens: int | None) -> float | None:
    return estimated_api_cost(model, stage, input_tokens, cached_tokens, output_tokens)


def _history_messages(rows, turn_window: int | None = None) -> list[dict[str, str]]:
    """Flatten ordered (question, answer, assistant_status) rows by whole turn."""
    selected_rows = rows[-turn_window:] if turn_window is not None else rows
    history: list[dict[str, str]] = []
    for question, answer, status in selected_rows:
        history.append({"role": "user", "content": question})
        if status == "completed" and answer:
            # Inline IDs in older answers are not evidence for this turn. If
            # retained, the model can reuse a stale citation from turn history.
            clean_answer = _INLINE_CHUNK_CITATIONS.sub("", answer).strip()
            history.append({"role": "assistant", "content": clean_answer})
    return history


class ConversationOrchestrator:
    def __init__(self, db: Session, query_rewriter: ConversationQueryRewriter | None = None,
                 memory_service: ConversationMemoryService | None = None,
                 summarizer: ConversationSummarizer | None = None):
        self.db = db
        self.query_rewriter = query_rewriter or ConversationQueryRewriter()
        self.memory_service = memory_service or ConversationMemoryService()
        self.summarizer = summarizer or ConversationSummarizer()

    def create(self, request: ConversationCreateRequest) -> ConversationResponse:
        repository = self.db.get(Repository, request.repository_id)
        if repository is None:
            raise ConversationNotFoundError("Repository not found.")
        if repository.status != "completed":
            raise ValueError("Repository indexing must be complete before starting a conversation.")
        selected = request.approach if request.mode == "normal" else None
        conversation = Conversation(
            repository_id=repository.id,
            title=(request.title or "New conversation").strip() or "New conversation",
            mode=request.mode,
            selected_approach=selected,
            configuration_snapshot={
                "token_budget": request.token_budget,
                "sliding_window_turns": settings.conversation_sliding_window_turns,
                "approaches": [selected] if selected else list(APPROACHES),
                "chat_model": settings.answer_model,
                "query_rewrite_model": settings.answer_model,
                "query_rewrite_input_token_limit": settings.conversation_query_rewrite_input_token_limit,
                "conversation_memory_top_k": settings.conversation_memory_top_k,
                "conversation_memory_min_similarity": settings.conversation_memory_min_similarity,
                "conversation_memory_recent_turns": settings.conversation_sliding_window_turns,
                "conversation_memory_max_chars": settings.conversation_memory_max_chars,
                "conversation_summary_min_unsummarized_turns": settings.conversation_summary_min_unsummarized_turns,
                "conversation_summary_trigger_tokens": settings.conversation_summary_trigger_tokens,
                "repository_commit_sha": repository.commit_sha,
                "ablation_preset": request.ablation_preset,
            },
        )
        self.db.add(conversation)
        for approach in ([selected] if selected else list(APPROACHES)):
            self.db.add(ConversationThread(conversation=conversation, approach=approach))
        self.db.commit()
        self.db.refresh(conversation)
        return self.get(conversation.id)

    def list_for_repository(self, repository_id: UUID) -> list[ConversationSummaryResponse]:
        conversations = self.db.scalars(
            select(Conversation).where(Conversation.repository_id == repository_id)
            .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        ).all()
        return [self._summary(item) for item in conversations]

    def get(self, conversation_id: UUID) -> ConversationResponse:
        conversation = self.db.get(Conversation, conversation_id)
        if conversation is None:
            raise ConversationNotFoundError("Conversation not found.")
        turns = self.db.scalars(
            select(ConversationTurn).where(ConversationTurn.conversation_id == conversation_id)
            .order_by(ConversationTurn.turn_number)
        ).all()
        return ConversationResponse(
            **self._summary(conversation).model_dump(),
            turns=[self._turn_response(turn) for turn in turns],
        )

    def get_turn(self, conversation_id: UUID, turn_number: int) -> ConversationTurnResponse:
        turn = self.db.scalar(select(ConversationTurn).where(
            ConversationTurn.conversation_id == conversation_id,
            ConversationTurn.turn_number == turn_number,
        ))
        if turn is None:
            raise ConversationNotFoundError("Conversation turn not found.")
        return self._turn_response(turn)

    def rename(self, conversation_id: UUID, request: ConversationRenameRequest) -> ConversationResponse:
        conversation = self._require(conversation_id)
        conversation.title = request.title.strip()
        conversation.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        return self.get(conversation_id)

    def delete(self, conversation_id: UUID) -> None:
        conversation = self._require(conversation_id)
        self.db.delete(conversation)
        self.db.commit()

    def metrics(self, conversation_id: UUID) -> ConversationMetricsResponse:
        conversation = self._require(conversation_id)
        turns = self.db.scalars(
            select(ConversationTurn).where(ConversationTurn.conversation_id == conversation_id)
        ).all()
        messages = self.db.scalars(
            select(ConversationMessage)
            .join(ConversationTurn, ConversationTurn.id == ConversationMessage.turn_id)
            .where(ConversationTurn.conversation_id == conversation_id, ConversationMessage.role == "assistant")
        ).all()
        usage = self.db.scalars(
            select(ConversationUsageRecord).join(
                ConversationTurn, ConversationTurn.id == ConversationUsageRecord.turn_id
            ).where(ConversationTurn.conversation_id == conversation_id)
            .order_by(ConversationUsageRecord.created_at)
        ).all()
        by_approach: dict[str, dict[str, Any]] = {}
        for message in messages:
            approach = message.configuration_snapshot.get("approach")
            if not approach:
                continue
            summary = by_approach.setdefault(approach, {
                "turns_completed": 0, "input_tokens": 0, "output_tokens": 0,
                "total_tokens": 0, "estimated_api_cost": 0.0,
                "estimated_api_cost_available": True,
                "retrieval_latency_ms": 0.0, "generation_latency_ms": 0.0,
                "total_latency_ms": 0.0, "failed_turns": 0,
            })
            if message.status == "completed":
                summary["turns_completed"] += 1
                for field in ("input_tokens", "output_tokens", "total_tokens"):
                    summary[field] += getattr(message, field) or 0
                for field in ("retrieval_latency_ms", "generation_latency_ms", "total_latency_ms"):
                    summary[field] += getattr(message, field) or 0.0
            elif message.status == "failed":
                summary["failed_turns"] += 1
        for approach, summary in by_approach.items():
            own = [item for item in usage if item.approach == approach]
            summary["input_tokens"] = sum(item.input_tokens or 0 for item in own)
            summary["output_tokens"] = sum(item.output_tokens or 0 for item in own)
            summary["total_tokens"] = sum(item.total_tokens or 0 for item in own)
            known_costs = [item.estimated_api_cost for item in own
                           if item.status == "completed" and item.estimated_api_cost is not None]
            summary["estimated_api_cost_available"] = bool(own) and len(known_costs) == len(own)
            # Expose known provider-call cost even if another call failed before
            # returning usage. The availability flag marks that subtotal partial.
            summary["estimated_api_cost"] = sum(known_costs) if known_costs else None
        shared_records = [item for item in usage if item.stage in {
            "query_embedding", "conversation_memory_query_embedding"
        } and item.approach is None]
        shared_cost = (
            sum(item.estimated_api_cost for item in shared_records)
            if shared_records and all(item.status == "completed" and item.estimated_api_cost is not None for item in shared_records)
            else None
        )
        combined_cost = (
            shared_cost + sum(item["estimated_api_cost"] or 0.0 for item in by_approach.values())
            if shared_cost is not None and all(item["estimated_api_cost_available"] for item in by_approach.values())
            else None
        )
        return ConversationMetricsResponse(
            conversation_id=conversation_id,
            total_turns=len(turns),
            by_approach=by_approach,
            shared_input_tokens=sum(item.input_tokens or 0 for item in shared_records),
            shared_estimated_api_cost=shared_cost,
            combined_estimated_api_cost=combined_cost,
            pricing_config_id=settings.llm_pricing_config_id,
            stage_usage=[self._usage(item) for item in usage],
        )

    def submit_turn(self, conversation_id: UUID, request: ConversationTurnRequest) -> ConversationTurnResponse:
        conversation = self._require(conversation_id, lock=True)
        if request.idempotency_key:
            existing = self.db.scalar(select(ConversationTurn).where(
                ConversationTurn.conversation_id == conversation_id,
                ConversationTurn.idempotency_key == request.idempotency_key,
            ))
            if existing:
                self.db.rollback()
                return self._turn_response(existing)
        active = self.db.scalar(select(ConversationTurn.id).where(
            ConversationTurn.conversation_id == conversation_id,
            ConversationTurn.status.in_(("pending", "processing")),
        ).limit(1))
        if active:
            self.db.rollback()
            raise ConversationBusyError("A turn is already running for this conversation.")
        repository = self.db.get(Repository, conversation.repository_id)
        if repository is None or repository.status != "completed":
            self.db.rollback()
            raise ValueError("The conversation repository is unavailable or not indexed.")
        turn_number = self.db.scalar(select(func.max(ConversationTurn.turn_number)).where(
            ConversationTurn.conversation_id == conversation_id
        )) or 0
        turn_number += 1
        approaches = [conversation.selected_approach] if conversation.mode == "normal" else list(APPROACHES)
        turn = ConversationTurn(
            conversation_id=conversation_id,
            turn_number=turn_number,
            idempotency_key=request.idempotency_key,
            question=request.question.strip(),
            status="processing",
            configuration_snapshot={
                "token_budget": request.token_budget,
                "repository_commit_sha": repository.commit_sha,
                "chat_model": settings.answer_model,
                "query_rewrite_model": settings.answer_model,
                "query_rewrite_input_token_limit": settings.conversation_query_rewrite_input_token_limit,
                "sliding_window_turns": settings.conversation_sliding_window_turns,
                "conversation_memory_top_k": settings.conversation_memory_top_k,
                "conversation_memory_min_similarity": settings.conversation_memory_min_similarity,
                "conversation_memory_max_chars": settings.conversation_memory_max_chars,
                "conversation_summary_min_unsummarized_turns": settings.conversation_summary_min_unsummarized_turns,
                "conversation_summary_trigger_tokens": settings.conversation_summary_trigger_tokens,
            },
        )
        self.db.add(turn)
        thread_by_approach = {
            thread.approach: thread
            for thread in self.db.scalars(select(ConversationThread).where(
                ConversationThread.conversation_id == conversation_id
            )).all()
        }
        assistant_by_approach = {}
        for approach in approaches:
            thread = thread_by_approach[approach]
            assistant = ConversationMessage(
                turn=turn, thread=thread, role="assistant", content="", status="pending",
                configuration_snapshot={"approach": approach},
            )
            self.db.add(assistant)
            assistant_by_approach[approach] = assistant
        if conversation.title == "New conversation" and turn_number == 1:
            conversation.title = turn.question[:78].strip() or "New conversation"
        conversation.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(turn)

        current_approach: str | None = None
        current_message_id: UUID | None = None
        def record_usage(event: dict[str, Any]) -> None:
            stage = event["stage"]
            # The first strategy that triggers a query embedding owns its actual
            # billable call. Cache hits emit no event, so that cost is never
            # duplicated for later strategies.
            approach = (
                None
                if stage == "query_embedding" and conversation.mode == "comparison"
                else current_approach
            )
            attempt = int(event.get("attempt_number", 1))
            conditions = [
                ConversationUsageRecord.turn_id == turn.id,
                ConversationUsageRecord.stage == stage,
                ConversationUsageRecord.attempt_number == attempt,
                ConversationUsageRecord.approach == approach,
            ]
            row = self.db.scalar(select(ConversationUsageRecord).where(*conditions))
            if event.get("status") == "started":
                row = ConversationUsageRecord(
                    turn_id=turn.id,
                    message_id=current_message_id,
                    approach=approach,
                    stage=stage,
                    attempt_number=attempt,
                    provider="openai",
                    model_name=event.get("model_name"),
                    status="started",
                )
                self.db.add(row)
            elif row is not None:
                row.status = event.get("status", row.status)
                row.model_name = event.get("model_name", row.model_name)
                row.input_tokens = event.get("input_tokens")
                row.cached_input_tokens = event.get("cached_input_tokens")
                row.output_tokens = event.get("output_tokens")
                if row.input_tokens is not None and row.output_tokens is not None:
                    row.total_tokens = row.input_tokens + row.output_tokens
                row.usage_estimated = event.get("usage_estimated")
                row.estimated_api_cost = _cost(
                    row.model_name, stage, row.input_tokens,
                    row.cached_input_tokens, row.output_tokens,
                )
                row.pricing_config_id = settings.llm_pricing_config_id
                row.latency_ms = event.get("latency_ms")
                row.provider_request_id = event.get("provider_request_id")
                row.error_message = event.get("error_message")
            self.db.commit()

        embedding_cache = QueryEmbeddingCache(usage_callback=record_usage)
        memory_query_vectors: dict[str, list[float]] = {}
        for approach in approaches:
            current_approach = approach
            assistant = assistant_by_approach[approach]
            current_message_id = assistant.id
            assistant.status = "processing"
            self.db.commit()
            history = self._history(thread_by_approach[approach].id, turn_number)
            if approach in {"experiment_2", "experiment_3"}:
                history = self._history(
                    thread_by_approach[approach].id,
                    turn_number,
                    turn_window=settings.conversation_sliding_window_turns,
                )
            history_tokens = estimate_tokens(json.dumps(history, ensure_ascii=False))
            started = perf_counter()
            rewrite_metadata = None
            memory_metadata: dict[str, Any] = {
                "status": "not_applicable" if approach == "experiment_1" else "no_older_memories",
                "retrieved_memories": [], "latency_ms": 0.0,
            }
            summary_metadata: dict[str, Any] = {"status": "not_applicable", "version": None,
                                                 "summary_text": "", "facts": [], "source_turn_numbers": []}
            context_allocation: dict[str, Any] = {"status": "not_applicable"}
            evidence_reuse_metadata: dict[str, Any] = {"status": "not_checked", "latency_ms": 0.0}
            reused_candidates = None
            retrieval_query = None
            try:
                conversation_dependent = is_conversation_dependent(turn.question)
                ablation = conversation.configuration_snapshot.get("ablation_preset", "full")
                if (ablation != "no_memory" and approach in {"experiment_2", "experiment_3"}
                        and conversation_dependent and self.memory_service.has_eligible_memories(
                            self.db, conversation.id, repository.id, approach, turn_number,
                            settings.conversation_sliding_window_turns,
                        )):
                    memory_started = perf_counter()
                    try:
                        if approach not in memory_query_vectors:
                            memory_query = self.memory_service.build_search_query(turn.question, history)
                            memory_query_vectors[approach] = self.memory_service.embed_query(
                                memory_query, usage_callback=record_usage,
                            )
                        memories = self.memory_service.retrieve(
                            self.db, conversation_id=conversation.id, repository_id=repository.id,
                            approach=approach, before_turn=turn_number,
                            recent_turns=settings.conversation_sliding_window_turns,
                            query_vector=memory_query_vectors[approach],
                        )
                        memory_metadata = {
                            "status": "retrieved" if memories else "no_relevant_memories",
                            "retrieved_memories": [item.as_dict() for item in memories],
                            "latency_ms": (perf_counter() - memory_started) * 1000,
                            "scope": {"conversation_id": str(conversation.id),
                                      "repository_id": str(repository.id), "approach": approach},
                        }
                        history.extend(item.as_context_message() for item in memories)
                    except Exception as memory_error:
                        self.db.rollback()
                        current_message_id = assistant.id
                        memory_query_vectors.pop(approach, None)
                        logger.exception("Conversation memory retrieval failed for turn %s (%s).",
                                         turn_number, approach)
                        memory_metadata = {
                            "status": "failed", "retrieved_memories": [],
                            "latency_ms": (perf_counter() - memory_started) * 1000,
                            "error": type(memory_error).__name__,
                        }
                if ablation == "no_summary" and approach in {"experiment_2", "experiment_3"}:
                    summary_metadata["status"] = "disabled_by_ablation"
                elif approach in {"experiment_2", "experiment_3"} and conversation_dependent:
                    try:
                        summary = self.summarizer.update_if_needed(
                            self.db, conversation_id=conversation.id, approach=approach,
                            before_turn=turn_number, recent_turns=settings.conversation_sliding_window_turns,
                            token_budget=request.token_budget,
                            usage_callback=record_usage,
                        )
                        summary_metadata = summary.as_dict()
                        summary_message = summary.as_context_message()
                        if summary_message:
                            history.insert(0, summary_message)
                    except Exception as summary_error:
                        self.db.rollback()
                        assistant = self.db.get(ConversationMessage, assistant.id)
                        logger.exception("Conversation summary update failed for turn %s (%s).",
                                         turn_number, approach)
                        summary_metadata["status"] = "failed"
                        summary_metadata["error"] = type(summary_error).__name__
                elif approach in {"experiment_2", "experiment_3"}:
                    summary_metadata["status"] = "skipped_standalone_question"
                if approach == "experiment_3":
                    if ablation == "fixed_window":
                        context_allocation = {"status": "disabled_by_ablation", "policy": "recent_window_and_memory_without_dynamic_allocation"}
                    else:
                        plan = allocate_conversation_context(
                            turn.question, history, token_budget=request.token_budget,
                            deduplicate=ablation != "no_dedup",
                        )
                        history = plan.messages
                        context_allocation = {"status": "applied", **plan.as_dict()}
                history_tokens = estimate_tokens(json.dumps(history, ensure_ascii=False))
                if approach == "experiment_3":
                    if ablation == "no_rewrite":
                        retrieval_query = turn.question
                        rewrite_metadata = {"status": "disabled_by_ablation", "original_question": turn.question,
                                            "retrieval_query": turn.question, "reason": "ablation preset",
                                            "latency_ms": 0.0, "api_call_made": False,
                                            "input_tokens": 0, "output_tokens": 0, "usage_estimated": False}
                    else:
                        rewrite = self.query_rewriter.rewrite(
                            turn.question, history, usage_callback=record_usage
                        )
                        rewrite_metadata = rewrite.as_dict()
                        retrieval_query = rewrite.retrieval_query
                cache_query = retrieval_query or turn.question
                if not conversation_dependent and ablation != "no_evidence_reuse":
                    reuse = lookup_reusable_evidence(
                        self.db, conversation_id=conversation.id, approach=approach,
                        before_turn=turn_number, retrieval_query=cache_query,
                        repository_id=repository.id, repository_commit_sha=repository.commit_sha,
                    )
                    reused_candidates = reuse.ranked_candidates if reuse.status == "hit" else None
                    evidence_reuse_metadata = {
                        "status": reuse.status, "latency_ms": reuse.latency_ms,
                        "source_turn_number": reuse.source_turn_number,
                        "reason": reuse.reason, "validated_chunk_count": len(reuse.chunk_ids),
                        "repository_commit_sha": repository.commit_sha,
                    }
                else:
                    evidence_reuse_metadata = {
                        "status": "skipped_context_dependent" if conversation_dependent else "disabled_by_ablation",
                        "latency_ms": 0.0,
                    }
                execution = self._strategy(approach).run(ExperimentInput(
                    db=self.db,
                    repository=repository,
                    question=turn.question,
                    token_budget=request.token_budget,
                    query_embedding_service=embedding_cache,
                    conversation_context=history,
                    usage_callback=record_usage,
                    retrieval_query=retrieval_query,
                    reused_ranked_candidates=reused_candidates,
                ))
                assistant.content = execution.answer
                assistant.status = "completed"
                assistant.evidence = [item.model_dump(mode="json") for item in execution.evidence]
                assistant.retrieved_chunk_ids = [str(item) for item in execution.retrieved_chunk_ids]
                assistant.ranked_chunk_ids = [str(item) for item in execution.ranked_chunk_ids]
                assistant.selected_chunk_ids = [str(item) for item in execution.selected_chunk_ids]
                assistant.model_name = settings.answer_model
                assistant.input_tokens = execution.input_tokens
                assistant.cached_input_tokens = execution.cached_input_tokens
                assistant.output_tokens = execution.output_tokens
                assistant.total_tokens = execution.total_tokens
                assistant.token_usage_estimated = execution.token_usage_estimated
                assistant.retrieval_latency_ms = execution.retrieval_latency_ms
                assistant.ranking_latency_ms = execution.ranking_latency_ms
                assistant.context_selection_latency_ms = execution.context_selection_latency_ms
                assistant.generation_latency_ms = execution.generation_latency_ms
                assistant.total_latency_ms = (perf_counter() - started) * 1000
                stage_trace = [
                    {"stage": "conversation_memory_retrieval", "status": memory_metadata.get("status", "not_applicable"),
                     "latency_ms": memory_metadata.get("latency_ms", 0.0),
                     "reason": "semantic memory is limited to eligible follow-ups"},
                    {"stage": "conversation_summary", "status": summary_metadata.get("status", "not_applicable"),
                     "latency_ms": summary_metadata.get("latency_ms", 0.0),
                     "reason": "summarizes older turns when the configured threshold is reached"},
                    {"stage": "context_allocation", "status": context_allocation.get("status", "not_applicable"),
                     "latency_ms": 0.0, "reason": "applies only to the complete conversational approach"},
                    {"stage": "query_rewrite", "status": rewrite_metadata.get("status", "not_applicable") if rewrite_metadata else "not_applicable",
                     "latency_ms": rewrite_metadata.get("latency_ms", 0.0) if rewrite_metadata else 0.0,
                     "reason": rewrite_metadata.get("reason", "not run for this approach") if rewrite_metadata else "not run for this approach"},
                    {"stage": "evidence_reuse", "status": evidence_reuse_metadata.get("status", "unknown"),
                     "latency_ms": evidence_reuse_metadata.get("latency_ms", 0.0),
                     "reason": evidence_reuse_metadata.get("reason", "cache lookup policy")},
                    {"stage": "retrieval", "status": "reused" if reused_candidates is not None else "completed", "latency_ms": execution.retrieval_latency_ms},
                    {"stage": "ranking", "status": "completed", "latency_ms": execution.ranking_latency_ms},
                    {"stage": "adaptive_retrieval", "status": "completed" if approach == "experiment_3" else "not_applicable",
                     "latency_ms": execution.adaptive_latency_ms},
                    {"stage": "context_selection", "status": "completed", "latency_ms": execution.context_selection_latency_ms},
                    {"stage": "answer_generation", "status": "completed", "latency_ms": execution.generation_latency_ms},
                ]
                assistant.configuration_snapshot = {
                    **execution.configuration,
                    "approach": approach,
                    "conversation_history_tokens": history_tokens,
                    "conversation_history_messages": len(history),
                    "history_policy": "full" if approach == "experiment_1" else "recent_plus_semantic_memory",
                    "sliding_window_turns": settings.conversation_sliding_window_turns if approach != "experiment_1" else None,
                    "repository_commit_sha": repository.commit_sha,
                    "chat_model": settings.answer_model,
                    "token_budget": request.token_budget,
                    "conversation_memory": memory_metadata,
                    "conversation_summary": summary_metadata,
                    "context_allocation": context_allocation,
                    "ablation_preset": ablation,
                    "stage_trace": stage_trace,
                    "retrieval_query": cache_query,
                    "evidence_reuse": evidence_reuse_metadata,
                }
                assistant.metrics = {
                    "retrieval_iterations": execution.retrieval_iterations,
                    "adaptive_latency_ms": execution.adaptive_latency_ms,
                    "llm_calls": execution.llm_calls,
                    "token_accounting": execution.token_accounting,
                    **({"query_rewrite": rewrite_metadata} if rewrite_metadata else {}),
                    "conversation_memory": memory_metadata,
                    "conversation_summary": summary_metadata,
                    "context_allocation": context_allocation,
                    "ablation_preset": ablation,
                    "stage_trace": stage_trace,
                    "evidence_reuse": evidence_reuse_metadata,
                }
                # Commit the answer before best-effort memory indexing. An
                # indexing failure must not roll back a successful generation.
                self.db.commit()
                if ablation != "no_memory" and approach in {"experiment_2", "experiment_3"}:
                    try:
                        indexed = self.memory_service.index_turn(
                            self.db, conversation_id=conversation.id, repository_id=repository.id,
                            approach=approach, turn_id=turn.id, turn_number=turn_number,
                            question=turn.question, answer=execution.answer,
                            repository_commit_sha=repository.commit_sha, usage_callback=record_usage,
                        )
                        memory_metadata["index_status"] = "indexed" if indexed else "skipped_empty_answer"
                        assistant.metrics = {**(assistant.metrics or {}), "conversation_memory": memory_metadata}
                    except Exception as memory_error:
                        self.db.rollback()
                        assistant = self.db.get(ConversationMessage, assistant.id)
                        logger.exception("Conversation memory indexing failed for turn %s (%s).",
                                         turn_number, approach)
                        memory_metadata["index_status"] = "failed"
                        memory_metadata["index_error"] = type(memory_error).__name__
                        assistant.metrics = {**(assistant.metrics or {}), "conversation_memory": memory_metadata}
                elif ablation == "no_memory":
                    memory_metadata["status"] = "disabled_by_ablation"
                    memory_metadata["index_status"] = "disabled_by_ablation"
                memory_index_usage = self.db.scalars(select(ConversationUsageRecord).where(
                    ConversationUsageRecord.turn_id == turn.id,
                    ConversationUsageRecord.approach == approach,
                    ConversationUsageRecord.stage == "conversation_memory_index_embedding",
                )).all()
                stage_trace.append({
                    "stage": "conversation_memory_indexing",
                    "status": memory_metadata.get("index_status", "not_applicable"),
                    "latency_ms": sum(item.latency_ms or 0.0 for item in memory_index_usage),
                    "reason": "indexes a completed turn for future follow-ups when enabled",
                })
                assistant.metrics = {**(assistant.metrics or {}),
                                     "conversation_memory": memory_metadata,
                                     "stage_trace": stage_trace}
                own_usage = self.db.scalars(select(ConversationUsageRecord).where(
                    ConversationUsageRecord.turn_id == turn.id,
                    ConversationUsageRecord.approach == approach,
                )).all()
                assistant.estimated_api_cost = (
                    sum(row.estimated_api_cost for row in own_usage)
                    if own_usage and all(
                        row.status == "completed" and row.estimated_api_cost is not None
                        for row in own_usage
                    ) else None
                )
                assistant.metrics = {
                    **(assistant.metrics or {}),
                    "estimated_api_cost_available": assistant.estimated_api_cost is not None,
                }
            except Exception as exc:
                self.db.rollback()
                # Reload records after rollback before writing the independent failure status.
                assistant = self.db.get(ConversationMessage, assistant.id)
                assistant.status = "failed"
                assistant.content = ""
                assistant.error_message = (
                    str(exc)[:500] if isinstance(exc, (ValueError, LookupError))
                    else f"{type(exc).__name__}: the approach failed; see API logs."
                )
                assistant.configuration_snapshot = {
                    "approach": approach,
                    "conversation_history_tokens": history_tokens,
                    "history_policy": "full" if approach == "experiment_1" else "recent_plus_semantic_memory",
                    "repository_commit_sha": repository.commit_sha,
                    "token_budget": request.token_budget,
                }
                failed_usage = self.db.scalars(select(ConversationUsageRecord).where(
                    ConversationUsageRecord.turn_id == turn.id,
                    ConversationUsageRecord.approach == approach,
                )).all()
                assistant.input_tokens = sum(row.input_tokens or 0 for row in failed_usage) or None
                assistant.cached_input_tokens = sum(row.cached_input_tokens or 0 for row in failed_usage) or None
                assistant.output_tokens = sum(row.output_tokens or 0 for row in failed_usage) or None
                assistant.total_tokens = (
                    assistant.input_tokens + assistant.output_tokens
                    if assistant.input_tokens is not None and assistant.output_tokens is not None else None
                )
                assistant.token_usage_estimated = (
                    any(row.usage_estimated for row in failed_usage if row.usage_estimated is not None)
                    if failed_usage else None
                )
                known_failed_costs = [row.estimated_api_cost for row in failed_usage
                                      if row.status == "completed" and row.estimated_api_cost is not None]
                assistant.estimated_api_cost = sum(known_failed_costs) if known_failed_costs else None
                assistant.metrics = {
                    **(assistant.metrics or {}),
                    "estimated_api_cost_available": bool(failed_usage)
                    and len(known_failed_costs) == len(failed_usage),
                }
                if rewrite_metadata is not None:
                    assistant.metrics = {**(assistant.metrics or {}), "query_rewrite": rewrite_metadata}
                assistant.metrics = {**(assistant.metrics or {}), "conversation_memory": memory_metadata}
            self.db.commit()
            current_message_id = None
        result_messages = [assistant_by_approach[key] for key in approaches]
        self.db.refresh(turn)
        statuses = [item.status for item in result_messages]
        turn.status = "completed" if all(x == "completed" for x in statuses) else (
            "partial" if any(x == "completed" for x in statuses) else "failed"
        )
        turn.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        return self._turn_response(turn)

    def _strategy(self, approach: str):
        if approach == "experiment_1":
            return BaselineTopKExperiment()
        if approach == "experiment_2":
            return HybridWeightedExperiment()
        return CompleteCodePilotExperiment()

    def _require(self, conversation_id: UUID, lock: bool = False) -> Conversation:
        query = select(Conversation).where(Conversation.id == conversation_id)
        if lock:
            query = query.with_for_update()
        conversation = self.db.scalar(query)
        if conversation is None:
            raise ConversationNotFoundError("Conversation not found.")
        return conversation

    def _history(
        self, thread_id: UUID, before_turn: int, turn_window: int | None = None
    ) -> list[dict[str, str]]:
        rows = self.db.execute(
            select(ConversationTurn.question, ConversationMessage.content, ConversationMessage.status)
            .outerjoin(ConversationMessage, (
                (ConversationMessage.turn_id == ConversationTurn.id)
                & (ConversationMessage.thread_id == thread_id)
                & (ConversationMessage.role == "assistant")
            ))
            .where(ConversationTurn.conversation_id == self.db.scalar(
                select(ConversationThread.conversation_id).where(ConversationThread.id == thread_id)
            ), ConversationTurn.turn_number < before_turn)
            .order_by(ConversationTurn.turn_number)
        ).all()
        return _history_messages(rows, turn_window)

    def _summary(self, conversation: Conversation) -> ConversationSummaryResponse:
        count = self.db.scalar(select(func.count(ConversationTurn.id)).where(
            ConversationTurn.conversation_id == conversation.id
        )) or 0
        return ConversationSummaryResponse(
            id=conversation.id, repository_id=conversation.repository_id, title=conversation.title,
            mode=conversation.mode, selected_approach=conversation.selected_approach,
            created_at=_iso(_aware(conversation.created_at)),
            updated_at=_iso(_aware(conversation.updated_at)), turn_count=count,
        )

    def _turn_response(self, turn: ConversationTurn) -> ConversationTurnResponse:
        messages = self.db.scalars(select(ConversationMessage).where(
            ConversationMessage.turn_id == turn.id,
            ConversationMessage.role == "assistant",
        ).order_by(ConversationMessage.created_at)).all()
        results = []
        for message in messages:
            approach = message.configuration_snapshot.get("approach", "experiment_3")
            error_message = message.error_message
            if error_message == "The answer cited a chunk that was not selected.":
                error_message = (
                    "The answer was withheld because it cited a chunk that was not in this turn's "
                    "selected repository evidence. The model may have reused a stale citation from "
                    "an earlier turn; no answer is shown because that source could not be verified."
                )
            records = self.db.scalars(select(ConversationUsageRecord).where(
                ConversationUsageRecord.message_id == message.id
            ).order_by(ConversationUsageRecord.created_at)).all()
            approach_records = [row for row in records if row.approach == approach]
            known_costs = [row.estimated_api_cost for row in approach_records
                           if row.status == "completed" and row.estimated_api_cost is not None]
            cost_available = bool(approach_records) and len(known_costs) == len(approach_records)
            recorded_cost = sum(known_costs) if known_costs else None
            fallback_input = sum(row.input_tokens or 0 for row in approach_records) or None
            fallback_output = sum(row.output_tokens or 0 for row in approach_records) or None
            results.append(ConversationApproachResult(
                approach=approach,
                approach_name=APPROACHES[approach],
                status=message.status,
                answer=message.content or None,
                error_message=error_message,
                evidence=message.evidence or [],
                retrieved_chunk_ids=message.retrieved_chunk_ids or [],
                ranked_chunk_ids=message.ranked_chunk_ids or [],
                selected_chunk_ids=message.selected_chunk_ids or [],
                model_name=message.model_name,
                input_tokens=message.input_tokens if message.input_tokens is not None else fallback_input,
                cached_input_tokens=message.cached_input_tokens,
                output_tokens=message.output_tokens if message.output_tokens is not None else fallback_output,
                total_tokens=message.total_tokens if message.total_tokens is not None else (
                    fallback_input + fallback_output
                    if fallback_input is not None and fallback_output is not None else None
                ),
                estimated_api_cost=recorded_cost if approach_records else message.estimated_api_cost,
                estimated_api_cost_available=cost_available if approach_records else (message.metrics or {}).get(
                    "estimated_api_cost_available", message.estimated_api_cost is not None
                ),
                token_usage_estimated=message.token_usage_estimated,
                conversation_history_tokens=message.configuration_snapshot.get("conversation_history_tokens"),
                retrieval_latency_ms=message.retrieval_latency_ms,
                ranking_latency_ms=message.ranking_latency_ms,
                context_selection_latency_ms=message.context_selection_latency_ms,
                generation_latency_ms=message.generation_latency_ms,
                total_latency_ms=message.total_latency_ms,
                metrics=message.metrics or {},
                configuration=message.configuration_snapshot or {},
                query_rewrite=message.metrics.get("query_rewrite") if message.metrics else None,
                conversation_memory=message.metrics.get("conversation_memory", {}) if message.metrics else {},
                conversation_summary=message.metrics.get("conversation_summary", {}) if message.metrics else {},
                context_allocation=message.metrics.get("context_allocation", {}) if message.metrics else {},
                usage_records=[self._usage(row) for row in approach_records],
            ))
        shared = self.db.scalars(select(ConversationUsageRecord).where(
            ConversationUsageRecord.turn_id == turn.id,
            ConversationUsageRecord.stage.in_(("query_embedding", "conversation_memory_query_embedding")),
            ConversationUsageRecord.approach.is_(None),
        )).all()
        shared_cost = (
            sum(item.estimated_api_cost for item in shared)
            if all(item.status == "completed" and item.estimated_api_cost is not None for item in shared)
            else None
        )
        return ConversationTurnResponse(
            id=turn.id, turn_number=turn.turn_number, question=turn.question, status=turn.status,
            created_at=_iso(_aware(turn.created_at)), completed_at=_iso(turn.completed_at),
            shared_input_tokens=sum(item.input_tokens or 0 for item in shared),
            shared_estimated_api_cost=shared_cost,
            results=results,
        )

    @staticmethod
    def _usage(item: ConversationUsageRecord) -> dict:
        return {
            "stage": item.stage, "approach": item.approach, "attempt_number": item.attempt_number,
            "provider": item.provider, "model_name": item.model_name, "status": item.status,
            "input_tokens": item.input_tokens, "cached_input_tokens": item.cached_input_tokens,
            "output_tokens": item.output_tokens, "total_tokens": item.total_tokens,
            "usage_estimated": item.usage_estimated, "estimated_api_cost": item.estimated_api_cost,
            "pricing_config_id": item.pricing_config_id, "latency_ms": item.latency_ms,
            "provider_request_id": item.provider_request_id, "error_message": item.error_message,
            "created_at": _iso(_aware(item.created_at)),
        }
