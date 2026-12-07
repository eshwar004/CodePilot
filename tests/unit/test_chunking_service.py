from pathlib import Path

from app.schemas import Document
from app.services.parser_service import ParserService
from app.services.semantic_chunking_service import SemanticChunkingService


def test_creates_module_class_function_hierarchy_with_exact_source() -> None:
    source = "class Service:\n    def run(self):\n        return 'ok'\n"
    document = ParserService().parse_document(Document(path=Path("service.py"), content=source))
    chunks = SemanticChunkingService().create_chunks([document])
    by_type = {chunk.chunk_type: chunk for chunk in chunks}
    module = by_type["module"]
    class_chunk = by_type["class"]
    function = by_type["function"]

    assert module.code == source
    assert class_chunk.code == source.encode()[class_chunk.start_byte:class_chunk.end_byte].decode()
    assert class_chunk.parent_chunk_id == module.id
    assert function.parent_chunk_id == class_chunk.id
    assert function.code == "def run(self):\n        return 'ok'"


def test_large_function_splits_only_at_top_level_statement_boundaries() -> None:
    source = "def process():\n" + "".join(f"    value_{i} = {i}\n" for i in range(8))
    document = ParserService().parse_document(Document(path=Path("large.py"), content=source))
    chunks = SemanticChunkingService(max_function_lines=4, target_subchunk_lines=3).create_chunks([document])
    function = next(chunk for chunk in chunks if chunk.chunk_type == "function")
    subchunks = [chunk for chunk in chunks if chunk.chunk_type == "function_subchunk"]

    assert len(subchunks) >= 2
    assert all(chunk.parent_chunk_id == function.id for chunk in subchunks)
    assert all(chunk.code.startswith("value_") for chunk in subchunks)
    assert all("def process" not in chunk.code for chunk in subchunks)
    assert all(chunk.code == source.encode()[chunk.start_byte:chunk.end_byte].decode() for chunk in subchunks)


def test_control_flow_statement_is_kept_whole_in_one_subchunk() -> None:
    source = "def process(flag):\n    if flag:\n" + "".join(
        f"        value_{i} = {i}\n" for i in range(8)
    ) + "    return flag\n"
    document = ParserService().parse_document(Document(path=Path("control.py"), content=source))
    chunks = SemanticChunkingService(max_function_lines=4, target_subchunk_lines=3).create_chunks([document])
    subchunks = [chunk for chunk in chunks if chunk.chunk_type == "function_subchunk"]

    assert len(subchunks) == 2
    control_chunk = next(chunk for chunk in subchunks if "if flag:" in chunk.code)
    assert control_chunk.code.count("value_") == 8


def test_nested_function_is_parented_under_its_function() -> None:
    source = "def outer():\n    def inner():\n        return 1\n    return inner()\n"
    document = ParserService().parse_document(Document(path=Path("nested.py"), content=source))
    chunks = SemanticChunkingService().create_chunks([document])
    outer = next(chunk for chunk in chunks if chunk.chunk_type == "function" and chunk.function_name == "outer")
    inner = next(chunk for chunk in chunks if chunk.chunk_type == "function" and chunk.function_name == "inner")

    assert inner.parent_chunk_id == outer.id
