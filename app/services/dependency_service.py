"""Resolve static Python imports, calls, class references, and inheritance."""

from __future__ import annotations

import builtins

from app.schemas import Chunk, DependencyEdge, Document

_BUILTINS = set(dir(builtins))


class DependencyExtractionService:
    """Build repository-local dependency edges and retain unresolved references."""

    @staticmethod
    def _relative_module(module: str, current_module: str, is_package: bool = False) -> str:
        if not module.startswith("."):
            return module
        level = len(module) - len(module.lstrip("."))
        explicit = module[level:]
        package = current_module if is_package else current_module.rpartition(".")[0]
        parts = package.split(".") if package else []
        keep = max(0, len(parts) - (level - 1))
        return ".".join(parts[:keep] + ([explicit] if explicit else []))

    @staticmethod
    def _unique(chunks: list[Chunk]) -> list[Chunk]:
        return list({chunk.id: chunk for chunk in chunks}.values())

    @staticmethod
    def _resolve(candidates: list[Chunk]) -> tuple[Chunk | None, str]:
        candidates = DependencyExtractionService._unique(candidates)
        if len(candidates) == 1:
            return candidates[0], "resolved"
        if len(candidates) > 1:
            return None, "ambiguous"
        return None, "unresolved"

    @staticmethod
    def _local_symbols(chunks: list[Chunk], module: str, name: str) -> list[Chunk]:
        return [
            chunk
            for chunk in chunks
            if chunk.module_name == module
            and chunk.chunk_type in {"class", "function"}
            and (chunk.symbol_name == name or chunk.function_name == name)
        ]

    @staticmethod
    def _local_classes(chunks: list[Chunk], module: str, name: str) -> list[Chunk]:
        return [
            chunk
            for chunk in chunks
            if chunk.module_name == module
            and chunk.chunk_type == "class"
            and chunk.symbol_name == name
        ]

    @staticmethod
    def _module_candidates(modules: dict[str, Chunk], module: str) -> list[Chunk]:
        candidate = modules.get(module)
        return [candidate] if candidate else []

    @staticmethod
    def _resolve_module_symbol(
        module: str,
        symbol: str | None,
        modules: dict[str, Chunk],
        chunks: list[Chunk],
    ) -> list[Chunk]:
        if symbol:
            symbol_matches = DependencyExtractionService._local_symbols(chunks, module, symbol)
            if symbol_matches:
                return symbol_matches
            submodule = modules.get(f"{module}.{symbol}")
            if submodule is not None:
                return [submodule]
        return DependencyExtractionService._module_candidates(modules, module)

    @staticmethod
    def _source_for_context(document: Document, caller: str | None, chunks_by_module: dict[str, list[Chunk]]) -> Chunk | None:
        module_chunks = chunks_by_module.get(document.module_name or "", [])
        if caller:
            matches = [
                chunk
                for chunk in module_chunks
                if chunk.chunk_type == "function" and chunk.symbol_name == caller
            ]
            if len(matches) == 1:
                return matches[0]
        return next((chunk for chunk in module_chunks if chunk.chunk_type == "module"), None)

    @staticmethod
    def _class_chunk(document: Document, qualified_name: str, chunks_by_module: dict[str, list[Chunk]]) -> Chunk | None:
        matches = [
            chunk
            for chunk in chunks_by_module.get(document.module_name or "", [])
            if chunk.chunk_type == "class" and chunk.symbol_name == qualified_name
        ]
        return matches[0] if len(matches) == 1 else None

    def _resolve_call(
        self,
        document: Document,
        call_name: str,
        callee: str,
        receiver: str | None,
        source_chunk: Chunk,
        bindings: dict[str, list[tuple[str, str | None]]],
        modules: dict[str, Chunk],
        chunks: list[Chunk],
    ) -> tuple[Chunk | None, str]:
        module_name = document.module_name or ""

        if receiver in {"self", "cls"} and source_chunk.class_name:
            scoped = f"{source_chunk.class_name}.{call_name}"
            target, status = self._resolve(self._local_symbols(chunks, module_name, scoped))
            return target, status

        first, separator, remainder = callee.partition(".")
        binding_options = bindings.get(first, [])
        binding_candidates: list[Chunk] = []
        for imported_module, imported_symbol in binding_options:
            if imported_symbol:
                if not separator:
                    binding_candidates.extend(self._local_symbols(chunks, imported_module, imported_symbol))
                    imported_submodule = modules.get(f"{imported_module}.{imported_symbol}")
                    if imported_submodule is not None:
                        binding_candidates.append(imported_submodule)
                else:
                    scoped_symbol = f"{imported_symbol}.{call_name}"
                    binding_candidates.extend(self._local_symbols(chunks, imported_module, scoped_symbol))
                    imported_submodule = modules.get(f"{imported_module}.{imported_symbol}")
                    if imported_submodule is not None:
                        binding_candidates.extend(
                            self._local_symbols(chunks, imported_submodule.module_name or "", call_name)
                        )
            else:
                if not separator:
                    target_module, target_name = imported_module, call_name
                else:
                    suffix = callee[len(imported_module) + 1:] if callee.startswith(imported_module + ".") else remainder
                    target_module = f"{imported_module}.{suffix.rpartition('.')[0]}" if "." in suffix else imported_module
                    target_name = suffix.rpartition(".")[2]
                binding_candidates.extend(self._local_symbols(chunks, target_module, target_name))
        if binding_candidates:
            target, resolution = self._resolve(binding_candidates)
            if target is not None or resolution == "ambiguous":
                return target, resolution
        if binding_options:
            return None, "unresolved"

        if receiver:
            scoped = f"{receiver}.{call_name}"
            target, status = self._resolve(self._local_symbols(chunks, module_name, scoped))
            return target, status

        local_matches = self._local_symbols(chunks, module_name, call_name)
        if source_chunk.class_name and receiver is None:
            scoped = self._local_symbols(chunks, module_name, f"{source_chunk.class_name}.{call_name}")
            if scoped:
                local_matches = scoped
        if not local_matches:
            local_matches = [
                chunk
                for chunk in chunks
                if chunk.chunk_type == "function" and chunk.function_name == call_name
            ]
        return self._resolve(local_matches)

    def extract(self, documents: list[Document], chunks: list[Chunk]) -> list[DependencyEdge]:
        structural_chunks = [
            chunk for chunk in chunks if chunk.chunk_type in {"module", "class", "function"}
        ]
        chunks_by_module: dict[str, list[Chunk]] = {}
        modules: dict[str, Chunk] = {}
        for chunk in structural_chunks:
            module_name = chunk.module_name or ""
            chunks_by_module.setdefault(module_name, []).append(chunk)
            if chunk.chunk_type == "module":
                modules[module_name] = chunk

        edges: dict[tuple[str, str | None, str, str | None], DependencyEdge] = {}

        def add_edge(
            source: Chunk | None,
            target: Chunk | None,
            dependency_type: str,
            reference: str | None,
            resolution_status: str,
            confidence: float,
        ) -> None:
            if source is None:
                return
            target_id = target.id if target else None
            key = (source.id, target_id, dependency_type, reference if target is None else None)
            edges[key] = DependencyEdge(
                source_chunk_id=source.id,
                target_chunk_id=target_id,
                dependency_type=dependency_type,
                confidence=confidence,
                resolution_status=resolution_status,  # type: ignore[arg-type]
                unresolved_reference=reference if target is None else None,
            )

        for document in documents:
            module_name = document.module_name or ""
            module_source = next(
                (item for item in chunks_by_module.get(module_name, []) if item.chunk_type == "module"), None
            )
            bindings: dict[str, list[tuple[str, str | None]]] = {}
            for imported in document.imports:
                target_module_name = self._relative_module(
                    imported.module,
                    module_name,
                    is_package=document.path.name == "__init__.py",
                )
                if imported.is_from_import:
                    bound_name = imported.alias or imported.symbol or ""
                    bindings.setdefault(bound_name, []).append((target_module_name, imported.symbol))
                    target_candidates = self._resolve_module_symbol(
                        target_module_name, imported.symbol, modules, structural_chunks
                    )
                else:
                    bound_name = imported.alias or imported.module.split(".")[0]
                    bindings.setdefault(bound_name, []).append((target_module_name, None))
                    target_candidates = self._module_candidates(modules, target_module_name)
                target, resolution = self._resolve(target_candidates)
                add_edge(
                    module_source,
                    target,
                    "import",
                    None if target else f"{imported.module}:{imported.symbol or ''}",
                    resolution,
                    0.95 if target else 0.2,
                )

            for call in document.calls:
                source = self._source_for_context(document, call.caller, chunks_by_module)
                if source is None:
                    continue
                if call.name in _BUILTINS and call.receiver is None:
                    continue
                target, resolution = self._resolve_call(
                    document,
                    call.name,
                    call.callee,
                    call.receiver,
                    source,
                    bindings,
                    modules,
                    structural_chunks,
                )
                add_edge(
                    source,
                    target,
                    "method_call" if call.receiver else "function_call",
                    None if target else call.callee,
                    resolution,
                    0.9 if target else (0.15 if resolution == "ambiguous" else 0.25),
                )

            for parsed_class in document.classes:
                source = self._class_chunk(
                    document,
                    parsed_class.qualified_name or parsed_class.name,
                    chunks_by_module,
                )
                for base in parsed_class.bases:
                    base_leaf = base.split(".")[-1]
                    target_candidates = self._local_symbols(structural_chunks, module_name, base)
                    if not target_candidates:
                        target_candidates = self._local_symbols(structural_chunks, module_name, base_leaf)
                    if not target_candidates:
                        for imported_module, imported_symbol in bindings.get(base.split(".")[0], []):
                            if imported_symbol:
                                target_candidates.extend(
                                    self._local_classes(structural_chunks, imported_module, imported_symbol)
                                )
                                imported_submodule = modules.get(f"{imported_module}.{imported_symbol}")
                                if imported_submodule is not None:
                                    target_candidates.extend(
                                        self._local_classes(
                                            structural_chunks, imported_submodule.module_name or "", base_leaf
                                        )
                                    )
                            else:
                                target_candidates.extend(
                                    self._local_classes(structural_chunks, imported_module, base_leaf)
                                )
                    target, resolution = self._resolve(target_candidates)
                    add_edge(
                        source,
                        target,
                        "inheritance",
                        None if target else base,
                        resolution,
                        0.95 if target else 0.2,
                    )

            for reference in document.class_references:
                if reference.kind == "inheritance":
                    continue
                source = self._source_for_context(document, reference.context, chunks_by_module)
                if source is None:
                    continue
                name = reference.name
                leaf = name.split(".")[-1]
                candidates = self._local_symbols(structural_chunks, module_name, name)
                if not candidates:
                    candidates = self._local_symbols(structural_chunks, module_name, leaf)
                if not candidates:
                    for imported_module, imported_symbol in bindings.get(name.split(".")[0], []):
                        if imported_symbol:
                            candidates.extend(self._local_classes(structural_chunks, imported_module, imported_symbol))
                            imported_submodule = modules.get(f"{imported_module}.{imported_symbol}")
                            if imported_submodule is not None:
                                candidates.extend(
                                    self._local_classes(
                                        structural_chunks, imported_submodule.module_name or "", leaf
                                    )
                                )
                        else:
                            candidates.extend(self._local_classes(structural_chunks, imported_module, leaf))
                target, resolution = self._resolve(candidates)
                add_edge(
                    source,
                    target,
                    "class_reference",
                    None if target else name,
                    resolution,
                    0.85 if target else 0.2,
                )

        return sorted(
            edges.values(),
            key=lambda edge: (edge.source_chunk_id, edge.dependency_type, edge.target_chunk_id or "", edge.unresolved_reference or ""),
        )
