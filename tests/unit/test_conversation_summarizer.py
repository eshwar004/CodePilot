import pytest
from pydantic import ValidationError

from app.services.conversation_summarizer import ConversationSummarizer, SummaryDraft, SummaryFact, _normalize
from models.conversation import ConversationSummaryRecord


def test_summary_facts_require_turn_attribution_and_quote():
    fact = SummaryFact(statement="User wants query history preserved.", source_turn_number=2,
                      source_quote="preserve the query history")
    assert fact.source_turn_number == 2
    with pytest.raises(ValidationError):
        SummaryFact(statement="An unsupported statement", source_turn_number=0, source_quote="missing")


def test_quote_normalization_handles_transcript_whitespace_and_case():
    transcript = "User: Please preserve   query history across pages."
    quote = "preserve query history across pages."
    assert _normalize(quote) in _normalize(transcript)


def test_summary_records_are_versioned_per_conversation_and_branch():
    constraints = {item.name for item in ConversationSummaryRecord.__table__.constraints if item.name}
    assert "uq_conversation_summary_version" in constraints
    assert "facts" in ConversationSummaryRecord.__table__.c
    assert "source_turn_numbers" in ConversationSummaryRecord.__table__.c
    assert len(SummaryDraft(facts=[]).facts) == 0


def test_summary_role_is_explicit_and_old_summary_cost_is_not_reported_as_current_cost():
    fact = SummaryFact(statement="The user requested persistent history.", source_turn_number=3,
                       source_role="user", source_quote="persistent history")
    assert fact.source_role == "user"
    previous = type("Previous", (), {
        "facts": [], "version": 1, "summary_text": "Old summary", "source_turn_numbers": [1],
        "input_tokens": 20, "output_tokens": 10, "usage_estimated": False, "estimated_api_cost": 0.01,
    })()
    result = ConversationSummarizer._outcome(previous, "below_threshold", 0.0, 100)
    assert result.version == 1
    assert result.estimated_api_cost is None
    assert result.input_tokens is None
