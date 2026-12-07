"""Query mode route dispatch tests; database dependencies are mocked."""

import pytest

pytest.importorskip("sqlalchemy")

from uuid import uuid4

from app.api.routes import queries
from app.schemas import RepositoryQueryRequest, RepositoryQueryResponse


def test_normal_query_route_invokes_only_complete_pipeline(monkeypatch):
    repository = type("RepositoryStub", (), {"id": uuid4()})()
    database = type("DatabaseStub", (), {"get": lambda self, _model, _id: repository})()
    calls = []

    class CompletePipeline:
        def __init__(self, _db):
            calls.append("complete_constructed")

        def execute(self, _repository, request):
            calls.append(("complete", request.mode))
            return "normal-result"

    class EvaluationPipeline:
        def __init__(self, _db):
            calls.append("evaluation_constructed")

    monkeypatch.setattr(queries, "QueryOrchestrator", CompletePipeline)
    monkeypatch.setattr(queries, "EvaluationOrchestrator", EvaluationPipeline)

    response = queries.query_repository(
        repository.id,
        RepositoryQueryRequest(question="What does refresh_token do?"),
        database,
    )

    assert response == "normal-result"
    assert calls == ["complete_constructed", ("complete", "normal")]


def test_evaluation_query_route_invokes_only_evaluation_pipeline(monkeypatch):
    repository = type("RepositoryStub", (), {"id": uuid4()})()
    database = type("DatabaseStub", (), {"get": lambda self, _model, _id: repository})()
    calls = []

    class CompletePipeline:
        def __init__(self, _db):
            calls.append("complete_constructed")

    class EvaluationPipeline:
        def __init__(self, _db):
            calls.append("evaluation_constructed")

        def run(self, _repository, request):
            calls.append(("evaluation", request.mode))
            return "evaluation-result"

    monkeypatch.setattr(queries, "QueryOrchestrator", CompletePipeline)
    monkeypatch.setattr(queries, "EvaluationOrchestrator", EvaluationPipeline)

    response = queries.query_repository(
        repository.id,
        RepositoryQueryRequest(question="What does refresh_token do?", mode="evaluation"),
        database,
    )

    assert response == "evaluation-result"
    assert calls == ["evaluation_constructed", ("evaluation", "evaluation")]
