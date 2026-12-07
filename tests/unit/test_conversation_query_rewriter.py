from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.conversation_query_rewriter import ConversationQueryRewriter, query_needs_rewrite


class FakeCompletions:
    def __init__(self, content=None, error=None):
        self.content = content or '{"standalone_query":"How does SemanticChunkingService.create_chunks split long functions?"}'
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))],
            usage=SimpleNamespace(
                prompt_tokens=120,
                completion_tokens=18,
                prompt_tokens_details=SimpleNamespace(cached_tokens=20),
            ),
            _request_id="request-123",
        )


def _fake_client(completions):
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def test_self_contained_and_topic_change_questions_skip_provider_call():
    completions = FakeCompletions()
    service = ConversationQueryRewriter(client=_fake_client(completions))
    history = [{"role": "user", "content": "Explain ranking."},
               {"role": "assistant", "content": "Ranking combines signals."}]

    standalone = service.rewrite("How does BM25 rank candidates?", history)
    topic_change = service.rewrite("New topic: how do I run the API?", history)
    no_history = service.rewrite("Explain the ranking service.", [])

    assert standalone.status == "not_needed"
    assert standalone.api_call_made is False
    assert standalone.retrieval_query == "How does BM25 rank candidates?"
    assert topic_change.status == "not_needed"
    assert no_history.reason.startswith("No prior conversation")
    assert completions.calls == []


def test_follow_up_is_rewritten_and_provider_usage_is_recorded():
    completions = FakeCompletions()
    service = ConversationQueryRewriter(client=_fake_client(completions))
    events = []
    history = [
        {"role": "user", "content": "How does SemanticChunkingService.create_chunks work?"},
        {"role": "assistant", "content": "It builds chunks from parsed definitions."},
    ]

    result = service.rewrite("Does it split long functions?", history, usage_callback=events.append)

    assert result.status == "rewritten"
    assert result.api_call_made is True
    assert result.retrieval_query == "How does SemanticChunkingService.create_chunks split long functions?"
    assert result.original_question == "Does it split long functions?"
    assert result.input_tokens == 120
    assert result.output_tokens == 18
    assert result.usage_estimated is False
    assert [event["status"] for event in events] == ["started", "completed"]
    assert events[-1]["cached_input_tokens"] == 20
    assert completions.calls[0]["temperature"] == 0
    assert "current_question" in completions.calls[0]["messages"][1]["content"]


def test_rewriter_keeps_the_original_when_model_returns_no_useful_rewrite():
    completions = FakeCompletions(content='{"standalone_query":"Can we optimize it?"}')
    service = ConversationQueryRewriter(client=_fake_client(completions))

    result = service.rewrite(
        "Can we optimize it?",
        [{"role": "assistant", "content": "The ranking service scores candidates."}],
    )

    assert result.status == "unchanged"
    assert result.api_call_made is True
    assert result.retrieval_query == "Can we optimize it?"


def test_provider_failure_falls_back_to_original_query_and_records_failure():
    completions = FakeCompletions(error=RuntimeError("provider unavailable"))
    service = ConversationQueryRewriter(client=_fake_client(completions))
    events = []

    result = service.rewrite(
        "Can we optimize it?",
        [{"role": "assistant", "content": "The weighted ranking stage scores candidates."}],
        usage_callback=events.append,
    )

    assert result.status == "failed"
    assert result.api_call_made is True
    assert result.retrieval_query == "Can we optimize it?"
    assert result.reason.endswith("original question.")
    assert [event["status"] for event in events] == ["started", "failed"]
    assert events[-1]["error_message"] == "RuntimeError"


def test_oversized_rewrite_context_is_not_silently_truncated(monkeypatch):
    monkeypatch.setattr(settings, "conversation_query_rewrite_input_token_limit", 256)
    completions = FakeCompletions()
    service = ConversationQueryRewriter(client=_fake_client(completions))
    history = [{"role": "assistant", "content": "ranking implementation " * 200}]

    result = service.rewrite("Can we optimize it?", history)

    assert result.status == "failed"
    assert result.api_call_made is False
    assert "input limit" in result.reason
    assert result.retrieval_query == "Can we optimize it?"
    assert completions.calls == []


@pytest.mark.parametrize("question", [
    "Can we optimize it?", "Why does that happen?", "And what about it?", "Tell me more.",
])
def test_follow_up_heuristic_identifies_references(question):
    assert query_needs_rewrite(question, [{"role": "assistant", "content": "prior result"}])

