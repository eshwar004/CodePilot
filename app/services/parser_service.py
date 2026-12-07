"""Tree-sitter structure extraction with Python AST semantic enrichment."""

from __future__ import annotations

import ast
from pathlib import Path
from tree_sitter import Language, Node, Parser
import tree_sitter_python

from app.schemas import Call, Class, ClassReference, Document, Function, Import


class ParserService:
    """Parse Python documents without allowing one syntax error to stop indexing."""

    def __init__(self) -> None:
        self.python_language = Language(tree_sitter_python.language())

    @staticmethod
    def _text(node: Node | None) -> str:
        return node.text.decode("utf-8", errors="replace") if node is not None else ""

    @staticmethod
    def _end_line(node: Node) -> int:
        row, column = node.end_point
        return max(node.start_point.row + 1, row + (1 if column else 0))

    @staticmethod
    def _parameter_names(parameters_node: Node | None) -> list[str]:
        if parameters_node is None:
            return []
        names: list[str] = []
        for parameter in parameters_node.named_children:
            if parameter.type in {"identifier", "keyword_separator", "positional_separator"}:
                if parameter.type == "identifier":
                    names.append(ParserService._text(parameter))
                continue
            identifiers = [
                node
                for node in parameter.named_children
                if node.type == "identifier"
            ]
            if identifiers:
                names.append(ParserService._text(identifiers[0]))
        return names

    def _extract_tree_sitter_structure(self, root: Node, document: Document) -> None:
        stack: list[tuple[Node, str | None]] = [(root, None)]
        while stack:
            node, enclosing_class = stack.pop()
            child_class = enclosing_class
            if node.type == "class_definition":
                name = self._text(node.child_by_field_name("name"))
                if name:
                    document.classes.append(
                        Class(
                            name=name,
                            qualified_name=f"{enclosing_class}.{name}" if enclosing_class else name,
                            start_byte=node.start_byte,
                            end_byte=node.end_byte,
                            start_line=node.start_point.row + 1,
                            end_line=self._end_line(node),
                        )
                    )
                    child_class = f"{enclosing_class}.{name}" if enclosing_class else name
            elif node.type == "function_definition":
                name = self._text(node.child_by_field_name("name"))
                if name:
                    document.functions.append(
                        Function(
                            name=name,
                            class_name=enclosing_class,
                            start_byte=node.start_byte,
                            end_byte=node.end_byte,
                            start_line=node.start_point.row + 1,
                            end_line=self._end_line(node),
                            parameters=self._parameter_names(node.child_by_field_name("parameters")),
                        )
                    )

            if node.type in {"import_statement", "import_from_statement"}:
                self._extract_import_statement(self._text(node), node, document)

            for child in reversed(node.named_children):
                stack.append((child, child_class))

    @staticmethod
    def _line_offsets(source: str) -> list[int]:
        offsets = [0]
        cursor = 0
        for line in source.splitlines(keepends=True):
            cursor += len(line.encode("utf-8"))
            offsets.append(cursor)
        return offsets

    @classmethod
    def _ast_byte_span(cls, node: ast.AST, line_offsets: list[int]) -> tuple[int, int]:
        start_line = getattr(node, "lineno", 1)
        start_column = getattr(node, "col_offset", 0)
        end_line = getattr(node, "end_lineno", start_line)
        end_column = getattr(node, "end_col_offset", start_column)
        start = line_offsets[min(start_line - 1, len(line_offsets) - 1)] + start_column
        end = line_offsets[min(end_line - 1, len(line_offsets) - 1)] + end_column
        return start, end

    @staticmethod
    def _source_segment(source: str, node: ast.AST) -> str:
        return ast.get_source_segment(source, node) or ast.unparse(node)

    def _extract_import_statement(self, source: str, ts_node: Node, document: Document) -> None:
        """Parse a Tree-sitter import node independently, including on bad files."""
        try:
            parsed = ast.parse(source)
        except (SyntaxError, ValueError):
            return
        line = ts_node.start_point.row + 1
        for statement in parsed.body:
            if isinstance(statement, ast.Import):
                for item in statement.names:
                    document.imports.append(
                        Import(
                            module=item.name,
                            alias=item.asname,
                            is_from_import=False,
                            line=line,
                            start_byte=ts_node.start_byte,
                            end_byte=ts_node.end_byte,
                        )
                    )
            elif isinstance(statement, ast.ImportFrom):
                module = "." * statement.level + (statement.module or "")
                for item in statement.names:
                    document.imports.append(
                        Import(
                            module=module,
                            symbol=item.name,
                            alias=item.asname,
                            is_from_import=True,
                            line=line,
                            start_byte=ts_node.start_byte,
                            end_byte=ts_node.end_byte,
                        )
                    )

    def _enrich_from_ast(self, tree: ast.Module, document: Document) -> None:
        source = document.content
        line_offsets = self._line_offsets(source)
        functions_by_location = {(item.name, item.start_byte): item for item in document.functions}
        classes_by_location = {(item.name, item.start_byte): item for item in document.classes}

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start, _ = self._ast_byte_span(node, line_offsets)
                parsed_function = functions_by_location.get((node.name, start))
                if parsed_function is not None:
                    arguments = node.args
                    parsed_function.parameters = [
                        argument.arg
                        for argument in (
                            list(arguments.posonlyargs)
                            + list(arguments.args)
                            + list(arguments.kwonlyargs)
                        )
                    ]
                    if arguments.vararg is not None:
                        parsed_function.parameters.append(arguments.vararg.arg)
                    if arguments.kwarg is not None:
                        parsed_function.parameters.append(arguments.kwarg.arg)
                    parsed_function.end_line = node.end_lineno or parsed_function.end_line
                    parsed_function.docstring = ast.get_docstring(node)
            elif isinstance(node, ast.ClassDef):
                start, _ = self._ast_byte_span(node, line_offsets)
                parsed_class = classes_by_location.get((node.name, start))
                if parsed_class is not None:
                    parsed_class.end_line = node.end_lineno or parsed_class.end_line
                    parsed_class.bases = [self._source_segment(source, base) for base in node.bases]
                    parsed_class.docstring = ast.get_docstring(node)

            if isinstance(node, ast.Import):
                for item in node.names:
                    start, end = self._ast_byte_span(node, line_offsets)
                    document.imports.append(
                        Import(
                            module=item.name,
                            alias=item.asname,
                            is_from_import=False,
                            line=node.lineno,
                            start_byte=start,
                            end_byte=end,
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                module = "." * node.level + (node.module or "")
                for item in node.names:
                    start, end = self._ast_byte_span(node, line_offsets)
                    document.imports.append(
                        Import(
                            module=module,
                            symbol=item.name,
                            alias=item.asname,
                            is_from_import=True,
                            line=node.lineno,
                            start_byte=start,
                            end_byte=end,
                        )
                    )

        document.module_docstring = ast.get_docstring(tree)
        self._extract_calls_and_class_references(tree, document, line_offsets)

    def _extract_calls_and_class_references(
        self, tree: ast.Module, document: Document, line_offsets: list[int]
    ) -> None:
        source = document.content

        class Visitor(ast.NodeVisitor):
            def __init__(self) -> None:
                self.class_stack: list[str] = []
                self.function_stack: list[str] = []

            def _context(self) -> str | None:
                scopes = self.class_stack + self.function_stack
                return ".".join(scopes) if scopes else None

            def _reference(self, node: ast.AST, kind: str) -> None:
                start, end = ParserService._ast_byte_span(node, line_offsets)
                name = ParserService._source_segment(source, node)
                document.class_references.append(
                    ClassReference(
                        name=name,
                        context=self._context(),
                        kind=kind,  # type: ignore[arg-type]
                        line=getattr(node, "lineno", 1),
                        start_byte=start,
                        end_byte=end,
                    )
                )

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                for base in node.bases:
                    self._reference(base, "inheritance")
                self.class_stack.append(node.name)
                self.generic_visit(node)
                self.class_stack.pop()

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                self.function_stack.append(node.name)
                if node.returns is not None:
                    self._annotation_references(node.returns)
                self.generic_visit(node)
                self.function_stack.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Call(self, node: ast.Call) -> None:
                start, end = ParserService._ast_byte_span(node, line_offsets)
                callee = ParserService._source_segment(source, node.func)
                if isinstance(node.func, ast.Attribute):
                    name = node.func.attr
                    receiver = ParserService._source_segment(source, node.func.value)
                elif isinstance(node.func, ast.Name):
                    name = node.func.id
                    receiver = None
                else:
                    name = callee
                    receiver = None
                document.calls.append(
                    Call(
                        name=name,
                        callee=callee,
                        receiver=receiver,
                        caller=self._context(),
                        line=node.lineno,
                        start_byte=start,
                        end_byte=end,
                    )
                )
                # Uppercase call targets are useful candidates, but are not
                # asserted to be classes because Python permits dynamic calls.
                if name[:1].isupper():
                    self._reference(node.func, "constructor_candidate")
                self.generic_visit(node)

            def visit_arg(self, node: ast.arg) -> None:
                if node.annotation is not None:
                    self._annotation_references(node.annotation)
                self.generic_visit(node)

            def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
                self._annotation_references(node.annotation)
                self.generic_visit(node)

            def _annotation_references(self, node: ast.AST) -> None:
                for candidate in ast.walk(node):
                    if isinstance(candidate, (ast.Name, ast.Attribute)):
                        self._reference(candidate, "annotation")

        Visitor().visit(tree)

    @staticmethod
    def _deduplicate(document: Document) -> None:
        document.imports = list(
            {
                (item.module, item.symbol, item.alias, item.is_from_import, item.line): item
                for item in document.imports
            }.values()
        )
        document.calls = list(
            {(item.start_byte, item.end_byte, item.callee): item for item in document.calls}.values()
        )
        document.class_references = list(
            {
                (item.start_byte, item.end_byte, item.kind, item.name): item
                for item in document.class_references
            }.values()
        )
        document.functions.sort(key=lambda item: (item.start_byte, item.end_byte))
        document.classes.sort(key=lambda item: (item.start_byte, item.end_byte))
        document.imports.sort(key=lambda item: (item.line, item.start_byte, item.module, item.symbol or ""))
        document.calls.sort(key=lambda item: (item.start_byte, item.end_byte))
        document.class_references.sort(key=lambda item: (item.start_byte, item.kind, item.name))

    def parse_document(self, document: Document) -> Document:
        """Populate a document's Python structure, replacing prior parse results."""
        if document.path.suffix.lower() != ".py":
            return document

        if document.path.name == "__init__.py":
            package_name = document.path.parent.as_posix().strip(".").replace("/", ".")
            document.module_name = package_name or document.path.stem
        else:
            document.module_name = document.path.with_suffix("").as_posix().replace("/", ".")
        document.module_docstring = None
        document.syntax_errors.clear()
        document.functions.clear()
        document.classes.clear()
        document.imports.clear()
        document.calls.clear()
        document.class_references.clear()

        parser = Parser(self.python_language)
        tree = parser.parse(document.content.encode("utf-8"))
        self._extract_tree_sitter_structure(tree.root_node, document)

        stack: list[Node] = [tree.root_node]
        while stack:
            node = stack.pop()
            if node.is_error or node.is_missing:
                label = "missing syntax node" if node.is_missing else "syntax error"
                document.syntax_errors.append(f"{label} near line {node.start_point.row + 1}")
            stack.extend(node.children)

        try:
            parsed = ast.parse(document.content, filename=document.path.as_posix())
        except (SyntaxError, ValueError, RecursionError) as exc:
            if isinstance(exc, SyntaxError):
                line = exc.lineno or 1
                document.syntax_errors.append(f"Python AST syntax error at line {line}: {exc.msg}")
            else:
                document.syntax_errors.append(f"Python AST could not analyze the file: {type(exc).__name__}")
        else:
            self._enrich_from_ast(parsed, document)

        document.syntax_errors = list(dict.fromkeys(document.syntax_errors))
        self._deduplicate(document)
        return document
