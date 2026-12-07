from uuid import uuid4

import pytest
from app.schemas import (ConversationApproachResult, ConversationCreateRequest, ConversationMetricsResponse,
                         ConversationQueryRewrite, ConversationTurnResponse)
from app.services.conversation_orchestrator import _cost, _history_messages
from app.services.evaluation.strategies import _select_with_answer_budget
from models.conversation import Conversation, ConversationMessage, ConversationThread, ConversationTurn


def test_full_conversation_history_keeps_user_and_successful_assistant_messages():
    history = _history_messages([
        ("Question 1", "Answer 1", "completed"),
        ("Question 2", "", "failed"),
        ("Question 3", "Answer 3", "completed"),
    ])

    assert history == [
        {"role": "user", "content": "Question 1"},
        {"role": "assistant", "content": "Answer 1"},
        {"role": "user", "content": "Question 2"},
        {"role": "user", "content": "Question 3"},
        {"role": "assistant", "content": "Answer 3"},
    ]


def test_sliding_window_selects_whole_turns_even_when_prior_turn_failed():
    history = _history_messages([
        ("Question 1", "Answer 1", "completed"),
        ("Question 2", "", "failed"),
        ("Question 3", "Answer 3", "completed"),
    ], turn_window=2)

    assert history == [
        {"role": "user", "content": "Question 2"},
        {"role": "user", "content": "Question 3"},
        {"role": "assistant", "content": "Answer 3"},
    ]


def test_stage_cost_uses_cached_input_rate_and_keeps_unknown_cost_unavailable():
    assert _cost("gpt-4o-mini", "answer_generation", 1000, 400, 100) == (
        (600 * 0.15 + 400 * 0.075 + 100 * 0.60) / 1_000_000
    )
    assert _cost("unknown-model", "answer_generation", 1000, 0, 100) is None
    assert _cost("text-embedding-3-small", "query_embedding", 100, 0, 0) == 0.000002
    assert _cost("text-embedding-3-small", "conversation_memory_embedding", 100, 0, 0) == 0.000002


def test_full_history_overflow_is_reported_instead_of_silently_truncated():
    with pytest.raises(ValueError, match="^Conversation context overflow:"):
        _select_with_answer_budget(
            "follow up", [], 1,
            [{"role": "user", "content": "A prior conversation turn " * 40}],
        )


def test_conversation_tables_cascade_from_conversation_and_enforce_branch_uniqueness():
    assert next(iter(Conversation.__table__.c.repository_id.foreign_keys)).ondelete == "CASCADE"
    assert next(iter(ConversationThread.__table__.c.conversation_id.foreign_keys)).ondelete == "CASCADE"
    assert next(iter(ConversationTurn.__table__.c.conversation_id.foreign_keys)).ondelete == "CASCADE"
    assert next(iter(ConversationMessage.__table__.c.thread_id.foreign_keys)).ondelete == "CASCADE"
    assert any(constraint.name == "uq_conversation_thread_approach"
               for constraint in ConversationThread.__table__.constraints)


def test_conversation_turn_response_serializes_partial_approach_failure():
    response = ConversationTurnResponse(
        id=uuid4(), turn_number=1, question="Explain retrieval", status="partial",
        created_at="2026-12-06T12:00:00+00:00", shared_input_tokens=0,
        shared_estimated_api_cost=0.0,
        results=[ConversationApproachResult(
            approach="experiment_1", approach_name="Traditional Conversational RAG",
            status="failed", error_message="upstream unavailable",
        ), ConversationApproachResult(
            approach="experiment_3", approach_name="Complete CodePilot Conversational AI",
            status="completed", answer="grounded response",
            conversation_memory={"status": "retrieved", "retrieved_memories": [{"turn_number": 2}]},
            conversation_summary={"status": "updated", "version": 2,
                                  "source_turn_numbers": [1, 2], "facts": [{"source_turn_number": 1}]},
            context_allocation={"status": "applied", "before_tokens": 900, "after_tokens": 120},
            query_rewrite=ConversationQueryRewrite(
                status="rewritten", original_question="Can we optimize it?",
                retrieval_query="How does the ranking service score candidates?",
                reason="Resolved references using the prior conversation.", latency_ms=12.5,
                api_call_made=True, input_tokens=120, output_tokens=18, usage_estimated=False,
            ),
        )],
    )

    payload = response.model_dump(mode="json")
    assert payload["status"] == "partial"
    assert payload["results"][0]["error_message"] == "upstream unavailable"
    assert payload["results"][0]["input_tokens"] is None
    assert payload["results"][1]["query_rewrite"]["retrieval_query"].startswith("How does the ranking")
    assert payload["results"][1]["conversation_memory"]["retrieved_memories"][0]["turn_number"] == 2
    assert payload["results"][1]["conversation_summary"]["version"] == 2
    assert payload["results"][1]["context_allocation"]["after_tokens"] == 120


def test_ablation_preset_and_cumulative_metrics_serialize():
    request = ConversationCreateRequest(repository_id=uuid4(), ablation_preset="no_evidence_reuse")
    assert request.ablation_preset == "no_evidence_reuse"
    metrics = ConversationMetricsResponse(
        conversation_id=uuid4(), total_turns=2, by_approach={}, shared_input_tokens=12,
        shared_estimated_api_cost=0.000001, combined_estimated_api_cost=0.000011,
        pricing_config_id="test-rates", stage_usage=[],
    ).model_dump(mode="json")
    assert metrics["combined_estimated_api_cost"] == 0.000011
    assert metrics["pricing_config_id"] == "test-rates"
