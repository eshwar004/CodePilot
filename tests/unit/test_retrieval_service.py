from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.services.retrieval.keyword_retriever import KeywordRetriever
from app.services.retrieval.semantic_retriever import SemanticRetriever
from app.services.retrieval.hybrid_retriever import HybridRetriever
from app.services.retrieval.schemas import RetrievedChunk
from models.chunk import CodeChunk


class FakeDB:
    def __init__(self, rows):
        self.rows = rows
        self.statement = None

    def execute(self, statement):
        self.statement = statement
        return SimpleNamespace(all=lambda: self.rows)


def _chunk(repository_id):
    return CodeChunk(
        id=uuid4(), repository_id=repository_id, document_id=uuid4(),
        chunk_type="function", symbol_name="refresh_token", class_name="Auth",
        module_name="auth", file_path="app/auth.py", start_line=10, end_line=20,
        start_byte=100, end_byte=300, source_code="def refresh_token(): return True",
        embedding_text="refresh token logic",
    )


def test_keyword_retriever_uses_postgres_fts_and_repository_scope():
    repository_id = uuid4()
    chunk = _chunk(repository_id)
    db = FakeDB([(chunk, 0.73)])

    results = KeywordRetriever(db).retrieve(repository_id, "refresh token", limit=7)
    sql = str(db.statement.compile(dialect=postgresql.dialect()))

    assert "websearch_to_tsquery" in sql
    assert "to_tsvector" in sql
    assert "code_chunks.repository_id" in sql
    assert results[0].chunk_id == chunk.id
    assert results[0].score == 0.73
    assert results[0].file_path == "app/auth.py"
    assert results[0].start_line == 10


def test_semantic_retriever_embeds_query_and_filters_repository_model_and_dimension():
    repository_id = uuid4()
    chunk = _chunk(repository_id)

    class FakeEmbeddingService:
        embedding_model = "text-embedding-3-small"
        embedding_dimension = 1536

        def __init__(self):
            self.queries = []

        def embed_query(self, query):
            self.queries.append(query)
            return [0.0] * self.embedding_dimension

    embedding_service = FakeEmbeddingService()
    db = FakeDB([(chunk, 0.2)])
    results = SemanticRetriever(db, embedding_service).retrieve(repository_id, "why refresh?", limit=5)
    sql = str(db.statement.compile(dialect=postgresql.dialect()))

    assert embedding_service.queries == ["why refresh?"]
    assert "code_chunks.repository_id" in sql
    assert "embeddings.embedding_model" in sql
    assert "embeddings.embedding_dimension" in sql
    assert "cosine_distance" not in sql  # Compiled as pgvector's <=> operator.
    assert "<=>" in sql
    assert results[0].score == 0.8
    assert results[0].symbol_name == "refresh_token"


def test_retrievers_return_empty_for_blank_query_without_database_or_embedding_calls():
    db = FakeDB([])

    assert KeywordRetriever(db).retrieve(uuid4(), "  ") == []

    class NeverEmbed:
        embedding_model = "text-embedding-3-small"
        embedding_dimension = 1536

        def embed_query(self, query):
            raise AssertionError("Blank queries should not be embedded.")

    assert SemanticRetriever(db, NeverEmbed()).retrieve(uuid4(), "  ") == []
    assert db.statement is None


def test_hybrid_retriever_reports_raw_candidates_and_millisecond_stage_times(monkeypatch):
    repository_id = uuid4()
    first = RetrievedChunk(uuid4(), .9, "a", "app/a.py", 1, 2, "function", "a", None, "app.a", None)
    second = RetrievedChunk(uuid4(), .8, "b", "app/b.py", 1, 2, "function", "b", None, "app.b", None)

    class Retriever:
        def __init__(self, results):
            self.results = results

        def retrieve(self, *_args, **_kwargs):
            return self.results

    ticks = iter([10.0, 10.012, 20.0, 20.003])
    monkeypatch.setattr("app.services.retrieval.hybrid_retriever.perf_counter", lambda: next(ticks))
    retriever = HybridRetriever(
        db=None,
        keyword_retriever=Retriever([first]),
        semantic_retriever=Retriever([first, second]),
    )

    ranked, retrieval_ms, ranking_ms, raw_candidates = retriever.retrieve_detailed(
        repository_id, "query", limit=10
    )

    assert round(retrieval_ms, 3) == 12.0
    assert round(ranking_ms, 3) == 3.0
    assert len(raw_candidates) == 2  # Deduplicated before fusion/ranking.
    assert len(ranked) == 2
