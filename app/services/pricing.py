"""Shared, explicit estimated API pricing for provider usage records."""
from app.core.config import settings


def estimated_api_cost(model: str | None, stage: str, input_tokens: int | None,
                       cached_input_tokens: int | None, output_tokens: int | None) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None
    cached = min(max(0, cached_input_tokens or 0), input_tokens)
    if stage == "query_embedding" or stage.endswith("_embedding"):
        if model != settings.embedding_pricing_model or settings.embedding_cost_per_million_tokens is None:
            return None
        return input_tokens * settings.embedding_cost_per_million_tokens / 1_000_000
    rates = (settings.chat_input_cost_per_million_tokens,
             settings.chat_cached_input_cost_per_million_tokens,
             settings.chat_output_cost_per_million_tokens)
    if model != settings.chat_pricing_model or any(rate is None for rate in rates):
        return None
    normal_rate, cached_rate, output_rate = rates
    return ((input_tokens - cached) * normal_rate + cached * cached_rate
            + output_tokens * output_rate) / 1_000_000
