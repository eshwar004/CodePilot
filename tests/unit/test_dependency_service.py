from pathlib import Path

from app.schemas import Document
from app.services.dependency_service import DependencyExtractionService
from app.services.parser_service import ParserService
from app.services.semantic_chunking_service import SemanticChunkingService


def _index_sources(sources: dict[str, str]):
    parser = ParserService()
    documents = [
        parser.parse_document(Document(path=Path(path), content=source))
        for path, source in sources.items()
    ]
    chunks = SemanticChunkingService().create_chunks(documents)
    edges = DependencyExtractionService().extract(documents, chunks)
    return documents, chunks, edges


def test_resolves_relative_imports_calls_and_inheritance_to_local_symbols() -> None:
    documents, chunks, edges = _index_sources(
        {
            "app/auth/token.py": "class TokenBase: ...\ndef refresh_token():\n    return True\n",
            "app/auth/controller.py": (
                "from .token import refresh_token as refresh\n"
                "from .token import TokenBase as Base\n"
                "class Controller(Base):\n"
                "    def update(self):\n"
                "        return refresh()\n"
            ),
        }
    )
    chunk_by_id = {chunk.id: chunk for chunk in chunks}
    edges_by_type = [edge for edge in edges if edge.resolution_status == "resolved"]

    assert documents[0].module_name == "app.auth.token"
    assert any(edge.dependency_type == "import" for edge in edges_by_type)
    assert any(
        edge.dependency_type == "inheritance"
        and chunk_by_id[edge.target_chunk_id].symbol_name == "TokenBase"
        for edge in edges_by_type
    )
    assert any(
        edge.dependency_type == "function_call"
        and chunk_by_id[edge.source_chunk_id].symbol_name == "Controller.update"
        and chunk_by_id[edge.target_chunk_id].function_name == "refresh_token"
        for edge in edges_by_type
    )


def test_records_unresolved_external_imports_and_dynamic_calls() -> None:
    _documents, _chunks, edges = _index_sources(
        {
            "app/controller.py": (
                "import requests\n"
                "class Controller:\n"
                "    def update(self, client):\n"
                "        requests.get('/health')\n"
                "        self.not_here()\n"
                "def not_here():\n"
                "    return None\n"
            ),
        }
    )

    unresolved = {(edge.dependency_type, edge.unresolved_reference) for edge in edges if edge.target_chunk_id is None}
    assert ("import", "requests:") in unresolved
    assert ("method_call", "self.not_here") in unresolved
    assert any(edge.resolution_status == "unresolved" for edge in edges)


def test_ambiguous_global_call_is_not_guessed() -> None:
    _documents, _chunks, edges = _index_sources(
        {
            "pkg/one.py": "def helper():\n    return 1\n",
            "pkg/two.py": "def helper():\n    return 2\n",
            "pkg/entry.py": "def run():\n    return helper()\n",
        }
    )

    assert any(
        edge.dependency_type == "function_call"
        and edge.unresolved_reference == "helper"
        and edge.resolution_status == "ambiguous"
        for edge in edges
    )


def test_parent_child_hierarchy_is_not_emitted_as_dependency_edges() -> None:
    _documents, _chunks, edges = _index_sources({"pkg/one.py": "def run():\n    return 1\n"})

    assert all(edge.dependency_type != "parent_child" for edge in edges)
