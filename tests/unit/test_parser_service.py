from pathlib import Path

from app.schemas import Document
from app.services.parser_service import ParserService


def test_extracts_structure_imports_calls_and_locations() -> None:
    source = '''"""module docs"""
from pkg.mod import Thing as T, helper
import os.path as osp

class Base: ...

class Service(Base):
    def run(self, value: T) -> str:
        obj = T(value)
        return self.render(osp.join(value, "ok"))

    def render(self, value):
        return value
'''
    document = ParserService().parse_document(Document(path=Path("service.py"), content=source))

    assert document.module_name == "service"
    assert document.module_docstring == "module docs"
    assert [(item.name, item.class_name, item.parameters) for item in document.functions] == [
        ("run", "Service", ["self", "value"]),
        ("render", "Service", ["self", "value"]),
    ]
    assert document.functions[0].start_line == 8
    assert document.functions[0].end_line == 10
    assert document.classes[1].bases == ["Base"]
    assert ("pkg.mod", "Thing", "T") in {
        (item.module, item.symbol, item.alias) for item in document.imports
    }
    assert ("os.path", None, "osp") in {
        (item.module, item.symbol, item.alias) for item in document.imports
    }
    assert any(call.callee == "self.render" and call.caller == "Service.run" for call in document.calls)
    assert any(reference.name == "Base" and reference.kind == "inheritance" for reference in document.class_references)
    assert not document.syntax_errors


def test_tree_sitter_offsets_are_utf8_bytes_and_chunk_slice_is_exact() -> None:
    source = 'label = "é"\ndef café(value):\n    return value\n'
    document = ParserService().parse_document(Document(path=Path("unicode.py"), content=source))
    function = document.functions[0]

    assert source.encode("utf-8")[function.start_byte:function.end_byte].decode("utf-8") == (
        "def café(value):\n    return value"
    )
    assert function.start_line == 2
    assert function.end_line == 3


def test_malformed_python_reports_errors_and_keeps_parseable_structure() -> None:
    source = "def valid(value):\n    return value\n\ndef broken(:\n    pass\n"
    document = ParserService().parse_document(Document(path=Path("broken.py"), content=source))

    assert any(function.name == "valid" for function in document.functions)
    assert document.syntax_errors


def test_reparsing_document_does_not_duplicate_extracted_entities() -> None:
    document = Document(path=Path("repeat.py"), content="import os\n\ndef run():\n    return os.getcwd()\n")
    parser = ParserService()
    parser.parse_document(document)
    parser.parse_document(document)

    assert len(document.functions) == 1
    assert len(document.imports) == 1
    assert len(document.calls) == 1
