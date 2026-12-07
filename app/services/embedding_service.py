"""Enriched, batched OpenAI embedding generation with bounded retries."""

from __future__ import annotations

import logging
import time
from typing import Any

from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError

from app.core.config import settings
from app.core.constants import EMBEDDING_DIMENSION
from app.schemas import Chunk, DependencyEdge, Document, EmbeddedChunk

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self, batch_size: int | None = None, client: Any | None = None):
        self.client = client
        self.batch_size = batch_size or settings.embedding_batch_size
        self.embedding_model = settings.embedding_model
        self.embedding_dimension = EMBEDDING_DIMENSION
        self.max_retries = settings.embedding_max_retries
        self.max_input_bytes = settings.max_embedding_input_bytes
        self.last_input_tokens: int | None = None

    def _get_client(self) -> Any:
        if self.client is None:
            secret = settings.openai_api_key
            api_key = secret.get_secret_value() if secret else None
            if not api_key:
                raise ValueError("OPENAI_API_KEY is required to generate embeddings.")
            self.client = OpenAI(
                api_key=api_key,
                timeout=settings.embedding_timeout_seconds,
                max_retries=0,
            )
        return self.client

    def _batch_chunks(self, chunks: list[Chunk]) -> list[list[Chunk]]:
        if self.batch_size <= 0:
            raise ValueError("Embedding batch size must be greater than zero.")
        return [chunks[index:index + self.batch_size] for index in range(0, len(chunks), self.batch_size)]

    def enrich_chunks(
        self,
        chunks: list[Chunk],
        documents: list[Document],
        dependencies: list[DependencyEdge],
        repository_name: str,
    ) -> None:
        """Build retrieval-oriented text while preserving `Chunk.code` unchanged."""
        chunks_by_id = {chunk.id: chunk for chunk in chunks}
        documents_by_path = {document.path.as_posix(): document for document in documents}
        details_by_chunk: dict[str, list[str]] = {}
        for edge in dependencies:
            source = chunks_by_id.get(edge.source_chunk_id)
            target = chunks_by_id.get(edge.target_chunk_id or "")
            if source is not None:
                if target is not None:
                    details_by_chunk.setdefault(source.id, []).append(
                        f"{edge.dependency_type}: {target.symbol_name or target.chunk_type} "
                        f"({target.file_path.as_posix()}:{target.start_line})"
                    )
                elif edge.unresolved_reference:
                    details_by_chunk.setdefault(source.id, []).append(
                        f"{edge.dependency_type}: unresolved {edge.unresolved_reference}"
                    )
            if target is not None and source is not None:
                details_by_chunk.setdefault(target.id, []).append(
                    f"referenced by: {source.symbol_name or source.chunk_type} "
                    f"({source.file_path.as_posix()}:{source.start_line})"
                )

        for chunk in chunks:
            document = documents_by_path.get(chunk.file_path.as_posix())
            purpose = chunk.purpose or (document.module_docstring if document else None)
            lines = [
                f"Repository: {repository_name}",
                f"File: {chunk.file_path.as_posix()}",
                f"Module: {chunk.module_name or ''}",
                f"Chunk type: {chunk.chunk_type}",
            ]
            if chunk.class_name:
                lines.append(f"Class: {chunk.class_name}")
            if chunk.symbol_name:
                lines.append(f"Symbol: {chunk.symbol_name}")
            if purpose:
                lines.append(f"Purpose/documentation: {purpose}")
            related = list(dict.fromkeys(details_by_chunk.get(chunk.id, [])))
            if related:
                lines.append("Dependencies:")
                lines.extend(f"- {detail}" for detail in related[:12])
            lines.extend(["Source code:", chunk.code])
            chunk.embedding_text = "\n".join(lines)

    def _bounded_text(self, chunk: Chunk) -> str:
        text = (chunk.embedding_text or chunk.code).strip()
        if not text:
            raise ValueError(f"Chunk {chunk.id} has no text to embed.")
        encoded = text.encode("utf-8")
        if len(encoded) > self.max_input_bytes:
            marker = b"\n[embedding input truncated]"
            if self.max_input_bytes <= len(marker):
                text = marker[: self.max_input_bytes].decode("utf-8", errors="ignore")
                chunk.embedding_text = text
                return text
            prefix_length = max(0, self.max_input_bytes - len(marker))
            text = encoded[:prefix_length].decode("utf-8", errors="ignore").rstrip() + marker.decode()
            chunk.embedding_text = text
        return text

    @staticmethod
    def _is_retryable(error: Exception) -> bool:
        if isinstance(error, (APIConnectionError, APITimeoutError, RateLimitError)):
            return True
        status_code = getattr(error, "status_code", None)
        return status_code == 429 or (isinstance(status_code, int) and status_code >= 500)

    def _request_embeddings(self, texts: list[str]) -> list[list[float]]:
        arguments: dict[str, Any] = {"model": self.embedding_model, "input": texts}
        if self.embedding_model.startswith("text-embedding-3"):
            arguments["dimensions"] = self.embedding_dimension

        for attempt in range(self.max_retries + 1):
            try:
                response = self._get_client().embeddings.create(**arguments)
                usage = getattr(response, "usage", None)
                self.last_input_tokens = getattr(usage, "prompt_tokens", None) if usage else None
                results = list(response.data)
                if results and all(getattr(item, "index", None) is not None for item in results):
                    results.sort(key=lambda item: item.index)
                if len(results) != len(texts):
                    raise ValueError("The embedding response count did not match the request count.")
                vectors = [list(item.embedding) for item in results]
                for vector in vectors:
                    if len(vector) != self.embedding_dimension:
                        raise ValueError(
                            f"Embedding dimension mismatch: expected {self.embedding_dimension}, got {len(vector)}."
                        )
                return vectors
            except Exception as exc:
                if attempt >= self.max_retries or not self._is_retryable(exc):
                    raise
                delay = min(2 ** attempt, 8)
                logger.warning(
                    "Embedding request failed with %s; retrying in %s seconds (%s/%s).",
                    type(exc).__name__,
                    delay,
                    attempt + 1,
                    self.max_retries,
                )
                time.sleep(delay)
        raise RuntimeError("Embedding retry loop ended unexpectedly.")

    def _embed_batch(self, batch: list[Chunk]) -> list[list[float]]:
        if not batch:
            return []
        texts = [self._bounded_text(chunk) for chunk in batch]
        logger.info("Generating embeddings for a batch of %s chunks.", len(batch))
        return self._request_embeddings(texts)

    def _create_embedded_chunks(
        self, chunks: list[Chunk], embeddings: list[list[float]]
    ) -> list[EmbeddedChunk]:
        if len(chunks) != len(embeddings):
            raise ValueError("Number of embeddings does not match number of chunks.")
        return [
            EmbeddedChunk(
                chunk=chunk,
                embedding=embedding,
                embedding_model=self.embedding_model,
                embedding_dimension=len(embedding),
            )
            for chunk, embedding in zip(chunks, embeddings, strict=True)
        ]

    def embed(self, chunks: list[Chunk]) -> list[EmbeddedChunk]:
        if not chunks:
            return []
        embedded_chunks: list[EmbeddedChunk] = []
        for batch in self._batch_chunks(chunks):
            embeddings = self._embed_batch(batch)
            embedded_chunks.extend(self._create_embedded_chunks(batch, embeddings))
        return embedded_chunks

    def embed_query(self, query: str) -> list[float]:
        """Embed a developer query with the same model and dimension as indexed chunks."""
        text = query.strip()
        if not text:
            raise ValueError("Query text must not be empty.")
        encoded = text.encode("utf-8")
        if len(encoded) > self.max_input_bytes:
            marker = "\n[query truncated]"
            marker_bytes = marker.encode("utf-8")
            if self.max_input_bytes <= len(marker_bytes):
                text = marker_bytes[: self.max_input_bytes].decode("utf-8", errors="ignore")
            else:
                prefix = encoded[: self.max_input_bytes - len(marker_bytes)].decode("utf-8", errors="ignore").rstrip()
                text = prefix + marker
        vectors = self._request_embeddings([text])
        return vectors[0]
