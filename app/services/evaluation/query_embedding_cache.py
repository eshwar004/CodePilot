"""Evaluation-run cache to compute an identical query vector only once."""

from app.services.embedding_service import EmbeddingService
from app.services.retrieval.context_selector import estimate_tokens


class QueryEmbeddingCache:
    def __init__(self, service: EmbeddingService | None = None, *, usage_callback=None):
        self.service = service or EmbeddingService()
        self.embedding_model = self.service.embedding_model
        self.embedding_dimension = self.service.embedding_dimension
        self._vectors: dict[str, list[float]] = {}
        self.api_calls = 0
        self.input_tokens_estimated = 0
        self.input_tokens_provider_reported = 0
        self.usage_estimated = False
        self.usage_callback = usage_callback

    def embed_query(self, query: str) -> list[float]:
        normalized = query.strip()
        if normalized not in self._vectors:
            self.api_calls += 1
            started_event = {"stage": "query_embedding", "attempt_number": self.api_calls,
                             "status": "started", "model_name": self.embedding_model}
            if self.usage_callback:
                self.usage_callback(started_event)
            from time import perf_counter
            started = perf_counter()
            try:
                self._vectors[normalized] = self.service.embed_query(normalized)
            except Exception as exc:
                if self.usage_callback:
                    self.usage_callback({**started_event, "status": "failed",
                                         "latency_ms": (perf_counter() - started) * 1000,
                                         "error_message": type(exc).__name__})
                raise
            actual = getattr(self.service, "last_input_tokens", None)
            if isinstance(actual, int):
                self.input_tokens_provider_reported += actual
                self.input_tokens_estimated += actual
            else:
                self.input_tokens_estimated += estimate_tokens(normalized)
                self.usage_estimated = True
            if self.usage_callback:
                self.usage_callback({
                    **started_event,
                    "status": "completed",
                    "input_tokens": actual if isinstance(actual, int) else estimate_tokens(normalized),
                    "cached_input_tokens": 0,
                    "output_tokens": 0,
                    "usage_estimated": not isinstance(actual, int),
                    "latency_ms": (perf_counter() - started) * 1000,
                })
        return list(self._vectors[normalized])
