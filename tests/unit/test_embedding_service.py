from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.core.constants import EMBEDDING_DIMENSION
from app.schemas import Chunk, DependencyEdge, Document
from app.services.embedding_service import EmbeddingService


def _chunk(identifier: str, code: str = "return 1") -> Chunk:
    return Chunk(
        id=identifier,
        code=code,
        file_path=Path("pkg/module.py"),
        chunk_type="function",
        symbol_name="run",
        function_name="run",
        module_name="pkg.module",
        start_byte=0,
        end_byte=len(code),
    )


class FakeEmbeddingClient:
    def __init__(self, response_factory=None):
        self.calls = []
        self.response_factory = response_factory
        self.embeddings = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.response_factory:
            return self.response_factory(kwargs, len(self.calls))
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=index, embedding=[float(index)] * EMBEDDING_DIMENSION)
                for index, _ in enumerate(kwargs["input"])
            ]
        )


def test_batches_requests_and_sorts_response_by_index() -> None:
    def response(kwargs, _attempt):
        if len(kwargs["input"]) == 1:
            return SimpleNamespace(
                data=[SimpleNamespace(index=0, embedding=[2.0] * EMBEDDING_DIMENSION)]
            )
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=1, embedding=[1.0] * EMBEDDING_DIMENSION),
                SimpleNamespace(index=0, embedding=[0.0] * EMBEDDING_DIMENSION),
            ]
        )

    client = FakeEmbeddingClient(response)
    chunks = [_chunk("one"), _chunk("two"), _chunk("three")]
    service = EmbeddingService(batch_size=2, client=client)
    result = service.embed(chunks)

    assert [len(call["input"]) for call in client.calls] == [2, 1]
    assert result[0].embedding[0] == 0.0
    assert result[1].embedding[0] == 1.0
    assert all(item.embedding_dimension == EMBEDDING_DIMENSION for item in result)
    assert client.calls[0]["dimensions"] == EMBEDDING_DIMENSION


def test_retries_rate_limited_requests_with_backoff() -> None:
    class RateLimited(Exception):
        status_code = 429

    def response(_kwargs, attempt):
        if attempt < 3:
            raise RateLimited("rate limited")
        return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[0.5] * EMBEDDING_DIMENSION)])

    client = FakeEmbeddingClient(response)
    service = EmbeddingService(client=client)
    with patch("app.services.embedding_service.time.sleep") as sleep:
        result = service.embed([_chunk("one")])

    assert len(result) == 1
    assert len(client.calls) == 3
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2]


def test_empty_input_does_not_require_api_key_or_call_client() -> None:
    client = FakeEmbeddingClient()
    assert EmbeddingService(client=client).embed([]) == []
    assert client.calls == []


def test_query_embedding_uses_same_model_and_dimension():
    client = FakeEmbeddingClient()
    service = EmbeddingService(client=client)

    vector = service.embed_query("Why does refresh_token return 401?")

    assert len(vector) == EMBEDDING_DIMENSION
    assert client.calls[0]["model"] == service.embedding_model
    assert client.calls[0]["dimensions"] == EMBEDDING_DIMENSION
    assert client.calls[0]["input"] == ["Why does refresh_token return 401?"]


def test_validates_vector_dimension_and_preserves_source_when_truncating() -> None:
    def bad_dimension(_kwargs, _attempt):
        return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[0.1, 0.2])])

    try:
        EmbeddingService(client=FakeEmbeddingClient(bad_dimension)).embed([_chunk("bad")])
    except ValueError as exc:
        assert "Embedding dimension mismatch" in str(exc)
    else:
        raise AssertionError("Expected embedding dimension validation to fail.")

    chunk = _chunk("long", "x" * 9000)
    service = EmbeddingService(client=FakeEmbeddingClient())
    embedded = service.embed([chunk])
    sent = service.client.calls[0]["input"][0]

    assert chunk.code == "x" * 9000
    assert len(sent.encode("utf-8")) <= service.max_input_bytes
    assert "embedding input truncated" in sent
    assert embedded[0].chunk.code == chunk.code


def test_enriched_text_contains_repository_metadata_and_dependency_context() -> None:
    source = _chunk("source")
    target = _chunk("target", "def helper(): pass")
    target.file_path = Path("pkg/helper.py")
    target.symbol_name = "helper"
    document = Document(path=Path("pkg/module.py"), content="def run():\n    return 1\n", module_name="pkg.module")
    edge = DependencyEdge(
        source_chunk_id=source.id,
        target_chunk_id=target.id,
        dependency_type="function_call",
        confidence=0.9,
        resolution_status="resolved",
    )

    EmbeddingService(client=FakeEmbeddingClient()).enrich_chunks(
        [source, target], [document], [edge], repository_name="demo"
    )

    assert "Repository: demo" in source.embedding_text
    assert "File: pkg/module.py" in source.embedding_text
    assert "function_call: helper (pkg/helper.py:1)" in source.embedding_text
    assert source.code == "return 1"
