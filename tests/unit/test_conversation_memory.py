from types import SimpleNamespace
from uuid import uuid4

from app.core.config import settings
from app.services.conversation_memory import ConversationMemoryService, RetrievedConversationMemory
from models.conversation import ConversationMemory


class FakeEmbeddingService:
    embedding_model = "test-embedding-model"
    last_input_tokens = 7

    def __init__(self):
        self.queries = []

    def embed_query(self, text):
        self.queries.append(text)
        self.last_input_tokens = 7
        return [0.25] * 1536


class FakeDb:
    def __init__(self, scalar_result=None, rows=()):
        self.scalar_result = scalar_result
        self.rows = list(rows)
        self.added = []
        self.flushed = False
        self.statement = None

    def scalar(self, statement):
        self.statement = statement
        return self.scalar_result

    def execute(self, statement):
        self.statement = statement
        return SimpleNamespace(all=lambda: self.rows)

    def add(self, row):
        self.added.append(row)

    def flush(self):
        self.flushed = True


def test_memory_embeddings_are_persisted_per_conversation_repository_and_approach():
    embeddings = FakeEmbeddingService()
    service = ConversationMemoryService(embeddings)
    db = FakeDb()
    conversation_id, repository_id, turn_id = uuid4(), uuid4(), uuid4()

    indexed = service.index_turn(
        db, conversation_id=conversation_id, repository_id=repository_id,
        approach="experiment_3", turn_id=turn_id, turn_number=5,
        question="What does retrieval do?", answer="It searches indexed code.",
        repository_commit_sha="abc123",
    )

    assert indexed is True
    memory = db.added[0]
    assert memory.conversation_id == conversation_id
    assert memory.repository_id == repository_id
    assert memory.approach == "experiment_3"
    assert memory.source_turn_number == 5
    assert "What does retrieval do?" in embeddings.queries[0]
    assert memory.embedding == [0.25] * 1536
    assert db.flushed
    assert any(c.name == "uq_conversation_memory_turn_approach" for c in ConversationMemory.__table__.constraints)


def test_indexed_memory_is_bounded_and_marks_truncated_content(monkeypatch):
    monkeypatch.setattr(settings, "conversation_memory_max_chars", 256)
    service = ConversationMemoryService(FakeEmbeddingService())
    db = FakeDb()
    service.index_turn(
        db, conversation_id=uuid4(), repository_id=uuid4(), approach="experiment_2",
        turn_id=uuid4(), turn_number=1, question="Question", answer="answer " * 200,
        repository_commit_sha=None,
    )
    memory = db.added[0]
    assert len(memory.content) <= 256
    assert memory.content_truncated is True
    assert memory.content.endswith("[conversation memory excerpt truncated]")


def test_memory_lookup_returns_only_above_threshold_and_marks_context_not_evidence(monkeypatch):
    monkeypatch.setattr(settings, "conversation_memory_min_similarity", 0.7)
    relevant = SimpleNamespace(source_turn_number=2, content="Asked about retrieval", repository_commit_sha="abc123", content_truncated=False)
    weak = SimpleNamespace(source_turn_number=1, content="Unrelated chat", repository_commit_sha=None, content_truncated=False)
    db = FakeDb(rows=[(relevant, 0.12), (weak, 0.5)])

    found = ConversationMemoryService.retrieve(
        db, conversation_id=uuid4(), repository_id=uuid4(), approach="experiment_3",
        before_turn=8, recent_turns=4, query_vector=[0.0] * 1536,
    )

    assert len(found) == 1
    assert found[0].turn_number == 2
    assert found[0].similarity == 0.88
    assert "not repository evidence" in found[0].as_context_message()["content"]
    sql = str(db.statement)
    assert "conversation_memories.conversation_id" in sql
    assert "conversation_memories.repository_id" in sql
    assert "conversation_memories.approach" in sql


def test_memory_lookup_skips_recent_only_history_without_querying_database():
    db = FakeDb()
    found = ConversationMemoryService.retrieve(
        db, conversation_id=uuid4(), repository_id=uuid4(), approach="experiment_2",
        before_turn=5, recent_turns=4, query_vector=[0.0] * 1536,
    )
    assert found == []
    assert db.statement is None


def test_memory_embedding_usage_is_reported():
    service = ConversationMemoryService(FakeEmbeddingService())
    events = []
    vector = service.embed_query("follow-up", usage_callback=events.append)
    assert vector == [0.25] * 1536
    assert [event["status"] for event in events] == ["started", "completed"]
    assert events[-1]["stage"] == "conversation_memory_query_embedding"
    assert events[-1]["input_tokens"] == 7
    assert events[-1]["usage_estimated"] is False


def test_memory_context_is_plain_conversation_context_with_provenance():
    item = RetrievedConversationMemory(3, "User asked: ...", 0.91, "deadbeef")
    payload = item.as_dict()
    assert payload["turn_number"] == 3
    assert payload["similarity"] == 0.91
    assert payload["source_commit_sha"] == "deadbeef"
    assert "not repository evidence" in item.as_context_message()["content"]
