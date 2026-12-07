from app.services.conversation_context import allocate_conversation_context, deduplicate_messages, is_conversation_dependent
from app.services.retrieval.context_selector import estimate_tokens


def test_deduplicate_messages_removes_only_exact_role_content_duplicates():
    messages = [
        {"role": "user", "content": "What is ranking?"},
        {"role": "assistant", "content": "The ranker scores candidates."},
        {"role": "user", "content": "What is ranking?"},
        {"role": "assistant", "content": "What is ranking?"},
    ]
    result, count, tokens_removed = deduplicate_messages(messages)
    assert len(result) == 3
    assert count == 1
    assert tokens_removed > 0


def test_followup_gets_auditable_context_budget_and_preserves_recent_turn_pair():
    history = [
        {"role": "user", "content": "Explain the ranking system."},
        {"role": "assistant", "content": "The ranker scores candidates."},
        {"role": "user", "content": "How does that work?"},
        {"role": "assistant", "content": "It compares semantic relevance."},
    ]
    plan = allocate_conversation_context("Why does it do that?", history, token_budget=6000,
                                         system_reserve=100, output_reserve=500)
    assert plan.dependent_followup
    assert plan.after_tokens <= plan.conversation_budget
    assert plan.repository_budget > 0
    assert plan.messages[-2:] == history[-2:]
    assert plan.as_dict()["context_utilization"] <= 1


def test_standalone_query_is_not_classified_as_followup():
    assert not is_conversation_dependent("How does SemanticChunkingService create chunks?")


def test_budget_zero_reserve_is_respected_and_allocation_is_bounded():
    plan = allocate_conversation_context(
        "What did we decide?", [{"role": "user", "content": "A prior decision"}],
        token_budget=500, system_reserve=0, output_reserve=0,
    )
    available = 500 - estimate_tokens("What did we decide?")
    assert plan.conversation_budget == min(available, max(64, int(available * 0.50)))
    assert plan.repository_budget == max(0, available - plan.after_tokens)


def test_ablation_can_disable_dedup_without_losing_duplicate_metrics():
    history = [{"role": "user", "content": "Same fact " * 30}] * 2
    deduped = allocate_conversation_context("Why is this relevant?", history, token_budget=1000)
    baseline = allocate_conversation_context("Why is this relevant?", history, token_budget=1000,
                                             deduplicate=False)
    assert deduped.duplicate_messages == 1
    assert baseline.duplicate_messages == 0
    assert baseline.before_tokens >= deduped.before_tokens
