import json
from types import SimpleNamespace
from uuid import uuid4

from app.services.generation.answer_generator import AnswerGenerator, UngroundedAnswerError
from app.services.retrieval.context_selector import ContextSelector
from app.services.retrieval.schemas import RankedChunk, RetrievedChunk
from app.services.retrieval.sufficiency_checker import SufficiencyAssessment


def _candidate():
    chunk = RetrievedChunk(
        chunk_id=uuid4(), score=0.9, source_code="def refresh_token():\n    return 401",
        file_path="app/auth.py", start_line=10, end_line=11, chunk_type="function",
        symbol_name="refresh_token", class_name="Auth", module_name="app.auth",
        parent_chunk_id=None,
    )
    return RankedChunk(
        chunk=chunk, keyword_rank=1, semantic_rank=1, rrf_score=0.03, final_score=1.0
    )


def _assessment(state="sufficient"):
    return SufficiencyAssessment(
        evidence_sufficient=state == "sufficient",
        confidence="high" if state == "sufficient" else "low",
        evidence_state=state,
        rationale="Implementation and target symbol are available." if state == "sufficient" else "Related behavior is missing.",
    )


class FakeClient:
    def __init__(self, content):
        self.content = content
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.content)))],
            usage=SimpleNamespace(
                prompt_tokens=123,
                completion_tokens=45,
                prompt_tokens_details=SimpleNamespace(cached_tokens=23),
            ),
        )


def _response(candidate, **overrides):
    response = {
        "answer": "The function currently returns 401 directly.",
        "root_cause": "The implementation returns a fixed unauthorized status.",
        "evidence": [{
            "chunk_id": str(candidate.chunk.chunk_id),
            "claim": "The function returns 401.",
        }],
        "suggested_fix": "Return the intended token refresh result after validation.",
        "confidence": "high",
        "evidence_sufficient": True,
        "uncertainty": None,
    }
    response.update(overrides)
    return response


def _context(candidate):
    return ContextSelector(
        token_budget=5000, reserved_output_tokens=500, system_instruction_reserve=600
    ).select("Why does refresh_token return 401?", [candidate])


def test_answer_generator_sends_only_selected_evidence_and_tracks_actual_usage():
    candidate = _candidate()
    client = FakeClient(_response(candidate))
    answer = AnswerGenerator(client=client, model="test-chat-model").generate(
        "Why does refresh_token return 401?", _context(candidate), _assessment(), retrieval_iterations=2
    )

    assert answer.answer.startswith("The function")
    assert answer.root_cause
    assert answer.evidence[0].chunk_id == candidate.chunk.chunk_id
    assert answer.evidence[0].file_path == candidate.chunk.file_path
    assert answer.input_tokens == 123
    assert answer.output_tokens == 45
    assert answer.total_tokens == 168
    assert answer.token_usage_estimated is False
    assert answer.cached_input_tokens == 23
    assert answer.token_accounting["final_answer_input_provider_reported_tokens"] == 123
    assert answer.token_accounting["final_answer_cached_input_provider_reported_tokens"] == 23
    assert answer.token_accounting["system_instructions_estimated_tokens"] > 0
    assert answer.token_accounting["retrieved_code_context_estimated_tokens"] > 0
    assert answer.token_accounting["stage_breakdown_is_estimated"] is True
    assert answer.retrieval_iterations == 2
    assert answer.selected_chunk_ids == [candidate.chunk.chunk_id]
    request = client.calls[0]
    assert request["response_format"]["type"] == "json_schema"
    assert str(candidate.chunk.chunk_id) in request["messages"][1]["content"]


def test_answer_generator_rejects_unselected_chunk_and_invalid_quote_citations():
    candidate = _candidate()
    invalid_id = _response(candidate)
    invalid_id["evidence"][0]["chunk_id"] = str(uuid4())
    try:
        AnswerGenerator(client=FakeClient(invalid_id)).generate(
            "Why?", _context(candidate), _assessment(), retrieval_iterations=1
        )
    except UngroundedAnswerError as exc:
        assert "not selected" in str(exc)
    else:
        raise AssertionError("Expected unselected chunk citation to fail validation.")

    invalid_quote = _response(candidate)
    invalid_quote["evidence"][0]["quote"] = "raise 401"
    try:
        AnswerGenerator(client=FakeClient(invalid_quote)).generate(
            "Why?", _context(candidate), _assessment(), retrieval_iterations=1
        )
    except Exception as exc:
        # The model is prohibited from supplying source locations or quotes; the
        # server derives those fields from the selected source chunk.
        assert "quote" in str(exc)
    else:
        raise AssertionError("Expected unsupported quote to fail validation.")


def test_answer_generator_never_overrides_insufficient_assessment_to_sufficient():
    candidate = _candidate()
    answer = AnswerGenerator(client=FakeClient(_response(candidate))).generate(
        "Why?", _context(candidate), _assessment("uncertain"), retrieval_iterations=3
    )

    assert answer.evidence_sufficient is False
    assert answer.confidence == "low"
    assert answer.uncertainty


def test_answer_generator_rejects_context_outside_total_input_budget():
    candidate = _candidate()
    context = ContextSelector(
        token_budget=10, reserved_output_tokens=2, system_instruction_reserve=1
    ).select("q", [candidate])
    try:
        AnswerGenerator(client=FakeClient(_response(candidate))).generate(
            "q", context, _assessment(), retrieval_iterations=1
        )
    except ValueError as exc:
        assert "exceeds the answer prompt budget" in str(exc)
    else:
        raise AssertionError("Expected answer generation to reject an over-budget prompt.")
