from types import SimpleNamespace
from uuid import uuid4

from app.services.conversation_evidence import lookup_reusable_evidence, normalize_query


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _Scalars:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class _DB:
    def __init__(self, rows, chunks):
        self.rows, self.chunks = rows, chunks

    def execute(self, _query):
        return _Rows(self.rows)

    def scalars(self, _query):
        return _Scalars(self.chunks)


def _fixture(commit="abc"):
    conversation_id, repository_id, chunk_id = uuid4(), uuid4(), uuid4()
    turn = SimpleNamespace(turn_number=1, question="Explain ranking")
    message = SimpleNamespace(
        configuration_snapshot={"repository_commit_sha": commit, "retrieval_query": "Explain ranking"},
        ranked_chunk_ids=[str(chunk_id)],
    )
    chunk = SimpleNamespace(
        id=chunk_id, source_code="def rank(): pass", file_path="app/ranker.py", start_line=1, end_line=1,
        chunk_type="function", symbol_name="rank", class_name=None, module_name="app", parent_chunk_id=None,
    )
    return conversation_id, repository_id, chunk_id, turn, message, chunk


def test_exact_query_same_commit_reuses_current_ranked_chunks():
    conversation, repository, chunk_id, turn, message, chunk = _fixture()
    result = lookup_reusable_evidence(
        _DB([(turn, message)], [chunk]), conversation_id=conversation, approach="experiment_3",
        before_turn=2, retrieval_query=" explain   RANKING ", repository_id=repository,
        repository_commit_sha="abc",
    )
    assert result.status == "hit"
    assert result.chunk_ids == [chunk_id]
    assert result.ranked_candidates[0].chunk.file_path == "app/ranker.py"


def test_repository_commit_change_invalidates_exact_query_cache():
    conversation, repository, _, turn, message, chunk = _fixture(commit="old")
    result = lookup_reusable_evidence(
        _DB([(turn, message)], [chunk]), conversation_id=conversation, approach="experiment_3",
        before_turn=2, retrieval_query="Explain ranking", repository_id=repository,
        repository_commit_sha="new",
    )
    assert result.status == "miss_stale_commit"
    assert result.ranked_candidates == []


def test_query_key_normalizes_whitespace_and_case():
    assert normalize_query("Explain  RANKING") == normalize_query(" explain ranking ")
