"""Hierarchical Python chunks with statement-safe large-function subchunks."""

from __future__ import annotations

import ast
from uuid import uuid4

from app.core.config import settings
from app.schemas import Chunk, Document, Function


class SemanticChunkingService:
    def __init__(self, max_function_lines: int | None = None, target_subchunk_lines: int | None = None):
        self.max_function_lines = max_function_lines or settings.max_function_lines
        self.target_subchunk_lines = target_subchunk_lines or settings.function_subchunk_target_lines

    @staticmethod
    def _byte_span(node: ast.AST, line_offsets: list[int]) -> tuple[int, int]:
        start_line = getattr(node, "lineno", 1)
        end_line = getattr(node, "end_lineno", start_line)
        start = line_offsets[min(start_line - 1, len(line_offsets) - 1)] + getattr(node, "col_offset", 0)
        end = line_offsets[min(end_line - 1, len(line_offsets) - 1)] + getattr(
            node, "end_col_offset", getattr(node, "col_offset", 0)
        )
        return start, end

    @staticmethod
    def _line_offsets(source: str) -> list[int]:
        offsets = [0]
        position = 0
        for line in source.splitlines(keepends=True):
            position += len(line.encode("utf-8"))
            offsets.append(position)
        return offsets

    def _function_statement_groups(
        self, document: Document, function: Function
    ) -> list[tuple[int, int, int, int]]:
        """Return grouped top-level body statement spans; never split a statement."""
        if function.end_line - function.start_line + 1 <= self.max_function_lines:
            return []
        try:
            tree = ast.parse(document.content, filename=document.path.as_posix())
        except (SyntaxError, ValueError, RecursionError):
            return []

        line_offsets = self._line_offsets(document.content)
        candidates = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function.name
            and self._byte_span(node, line_offsets)[0] == function.start_byte
        ]
        if not candidates:
            return []
        function_node = candidates[0]
        statements = function_node.body
        if len(statements) < 2:
            return []

        groups: list[tuple[int, int, int, int]] = []
        current: list[ast.stmt] = []
        current_start_line = 0

        def emit(items: list[ast.stmt]) -> None:
            if not items:
                return
            start_byte, _ = self._byte_span(items[0], line_offsets)
            _, end_byte = self._byte_span(items[-1], line_offsets)
            groups.append((start_byte, end_byte, items[0].lineno, items[-1].end_lineno or items[-1].lineno))

        for statement in statements:
            statement_end_line = statement.end_lineno or statement.lineno
            if current and statement_end_line - current_start_line + 1 > self.target_subchunk_lines:
                emit(current)
                current = []
            if not current:
                current_start_line = statement.lineno
            current.append(statement)
        emit(current)
        return groups if len(groups) > 1 else []

    @staticmethod
    def _source_slice(source_bytes: bytes, start_byte: int, end_byte: int) -> str:
        return source_bytes[start_byte:end_byte].decode("utf-8", errors="replace")

    @staticmethod
    def _smallest_container(child: Chunk, candidates: list[Chunk]) -> Chunk | None:
        containers = [
            candidate
            for candidate in candidates
            if candidate.start_byte <= child.start_byte
            and candidate.end_byte >= child.end_byte
            and candidate.id != child.id
        ]
        return min(containers, key=lambda item: item.end_byte - item.start_byte) if containers else None

    def create_chunks(self, documents: list[Document]) -> list[Chunk]:
        chunks: list[Chunk] = []
        for document in documents:
            source_bytes = document.content.encode("utf-8")
            end_line = max(1, len(document.content.splitlines()))
            module = Chunk(
                id=str(uuid4()),
                chunk_type="module",
                symbol_name=document.module_name or document.path.stem,
                module_name=document.module_name or document.path.stem,
                purpose=document.module_docstring,
                code=document.content,
                file_path=document.path,
                start_byte=0,
                end_byte=len(source_bytes),
                start_line=1,
                end_line=end_line,
            )

            class_chunks: list[Chunk] = []
            class_ids: dict[str, str] = {}
            for parsed_class in sorted(document.classes, key=lambda item: (item.start_byte, -item.end_byte)):
                qualified_name = parsed_class.qualified_name or parsed_class.name
                chunk = Chunk(
                    id=str(uuid4()),
                    chunk_type="class",
                    symbol_name=qualified_name,
                    class_name=qualified_name,
                    module_name=module.module_name,
                    purpose=parsed_class.docstring,
                    code=self._source_slice(source_bytes, parsed_class.start_byte, parsed_class.end_byte),
                    file_path=document.path,
                    start_byte=parsed_class.start_byte,
                    end_byte=parsed_class.end_byte,
                    start_line=parsed_class.start_line,
                    end_line=parsed_class.end_line,
                )
                parent_class = self._smallest_container(chunk, class_chunks)
                chunk.parent_chunk_id = parent_class.id if parent_class else module.id
                class_chunks.append(chunk)
                class_ids[qualified_name] = chunk.id

            function_chunks: list[Chunk] = []
            function_nodes: list[Chunk] = []
            for function in sorted(document.functions, key=lambda item: (item.start_byte, -item.end_byte)):
                function_qualname = f"{function.class_name}.{function.name}" if function.class_name else function.name
                chunk = Chunk(
                    id=str(uuid4()),
                    chunk_type="function",
                    symbol_name=function_qualname,
                    function_name=function.name,
                    class_name=function.class_name,
                    module_name=module.module_name,
                    purpose=function.docstring,
                    code=self._source_slice(source_bytes, function.start_byte, function.end_byte),
                    file_path=document.path,
                    start_byte=function.start_byte,
                    end_byte=function.end_byte,
                    start_line=function.start_line,
                    end_line=function.end_line,
                )
                containing_function = self._smallest_container(chunk, function_nodes)
                if containing_function is not None:
                    chunk.parent_chunk_id = containing_function.id
                    chunk.symbol_name = f"{containing_function.symbol_name}.{function.name}"
                else:
                    chunk.parent_chunk_id = class_ids.get(function.class_name or "", module.id)
                function_chunks.append(chunk)
                function_nodes.append(chunk)

                for index, (start, end, start_line, end_line) in enumerate(
                    self._function_statement_groups(document, function), start=1
                ):
                    function_chunks.append(
                        Chunk(
                            id=str(uuid4()),
                            chunk_type="function_subchunk",
                            symbol_name=f"{function_qualname}#block-{index}",
                            function_name=function.name,
                            class_name=function.class_name,
                            module_name=module.module_name,
                            purpose=function.docstring,
                            parent_chunk_id=chunk.id,
                            code=self._source_slice(source_bytes, start, end),
                            file_path=document.path,
                            start_byte=start,
                            end_byte=end,
                            start_line=start_line,
                            end_line=end_line,
                        )
                    )

            chunks.append(module)
            chunks.extend(class_chunks)
            chunks.extend(function_chunks)

        return chunks
