
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

class Settings(BaseSettings):
    # Accept the misspelled legacy variable without changing the user's .env.
    database_url: str = Field(validation_alias=AliasChoices("DATABASE_URL", "DATABSE_URL"))
    sql_echo: bool = True
    repository_storage_path: Path = Path("./repositories")
    max_repository_size_mb: int = Field(default=500, gt=0)
    max_files: int = Field(default=5000, gt=0)
    max_file_size_mb: int = Field(default=2, gt=0)
    clone_timeout_seconds: int = Field(default=180, gt=0)
    parser_file_timeout_seconds: int = Field(default=30, gt=0)
    max_function_lines: int = Field(default=80, gt=0)
    function_subchunk_target_lines: int = Field(default=40, gt=0)
    openai_api_key: SecretStr | None = None
    embedding_model: str = Field(
        default="text-embedding-3-small",
        validation_alias=AliasChoices("OPENAI_EMBEDDING_MODEL", "EMBEDDING_MODEL"),
    )
    embedding_batch_size: int = Field(default=64, gt=0)
    embedding_timeout_seconds: float = Field(default=30, gt=0)
    embedding_max_retries: int = Field(default=3, ge=0)
    max_embedding_input_bytes: int = Field(default=6000, gt=0)
    # Hybrid ranking defaults: RRF leads, while lexical and structural signals act as boosts.
    rrf_constant: int = Field(default=60, ge=1, validation_alias=AliasChoices("RRF_K", "RRF_CONSTANT"))
    experiment2_ranking_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "rrf": 0.55,
            "symbol_name_match": 0.25,
            "query_relevance": 0.15,
            "code_importance": 0.05,
        }
    )
    max_dependency_depth: int = Field(default=2, ge=1, le=5)
    max_dependency_chunks: int = Field(default=10, ge=0, le=100)
    max_retrieval_iterations: int = Field(default=3, ge=1, le=10)
    conversation_sliding_window_turns: int = Field(default=4, ge=1, le=50)
    conversation_query_rewrite_input_token_limit: int = Field(default=4000, ge=256, le=32000)
    conversation_memory_top_k: int = Field(default=3, ge=1, le=10)
    conversation_memory_min_similarity: float = Field(default=0.45, ge=0, le=1)
    conversation_memory_max_chars: int = Field(default=4000, ge=256, le=20000)
    conversation_summary_min_unsummarized_turns: int = Field(default=4, ge=2, le=30)
    conversation_summary_trigger_tokens: int = Field(default=2400, ge=256, le=24000)
    conversation_summary_input_token_limit: int = Field(default=12000, ge=512, le=64000)
    query_context_token_budget: int = Field(default=8000, gt=0, validation_alias=AliasChoices("DEFAULT_TOKEN_BUDGET", "QUERY_CONTEXT_TOKEN_BUDGET"))
    sufficiency_model: str = "gpt-4o-mini"
    answer_model: str = Field(default="gpt-4o-mini", validation_alias=AliasChoices("OPENAI_CHAT_MODEL", "ANSWER_MODEL"))
    answer_temperature: float = Field(default=0.1, ge=0, le=2, validation_alias=AliasChoices("EVALUATION_CHAT_TEMPERATURE", "ANSWER_TEMPERATURE"))
    experiment1_top_k: int = Field(default=8, ge=1, le=100, validation_alias="EXPERIMENT1_TOP_K")
    experiment2_candidate_limit: int = Field(default=20, ge=1, le=200, validation_alias="EXPERIMENT2_CANDIDATE_LIMIT")
    default_query_mode: Literal["normal", "evaluation"] = "normal"
    llm_pricing_config_id: str | None = Field(
        default="openai-standard-2026-12-06",
        validation_alias=AliasChoices("LLM_PRICING_CONFIG_ID"),
    )
    chat_pricing_model: str = Field(default="gpt-4o-mini", validation_alias="CHAT_PRICING_MODEL")
    chat_input_cost_per_million_tokens: float | None = Field(
        default=0.15, ge=0, validation_alias="CHAT_INPUT_COST_PER_MILLION_TOKENS"
    )
    chat_output_cost_per_million_tokens: float | None = Field(
        default=0.60, ge=0, validation_alias="CHAT_OUTPUT_COST_PER_MILLION_TOKENS"
    )
    chat_cached_input_cost_per_million_tokens: float | None = Field(
        default=0.075, ge=0, validation_alias="CHAT_CACHED_INPUT_COST_PER_MILLION_TOKENS"
    )
    embedding_pricing_model: str = Field(
        default="text-embedding-3-small", validation_alias="EMBEDDING_PRICING_MODEL"
    )
    embedding_cost_per_million_tokens: float | None = Field(
        default=0.02, ge=0, validation_alias="EMBEDDING_COST_PER_MILLION_TOKENS"
    )
    evaluation_dataset_path: Path = Field(default=Path("./evaluation_dataset.json"), validation_alias="EVALUATION_DATASET_PATH")
    reserved_output_tokens: int = Field(default=1200, ge=0, validation_alias=AliasChoices("EVALUATION_OUTPUT_TOKEN_LIMIT", "RESERVED_OUTPUT_TOKENS"))
    system_instruction_token_reserve: int = Field(default=600, ge=0)
    mmr_lambda: float = Field(default=0.72, ge=0, le=1)
    dependency_coverage_weight: float = Field(default=0.05, ge=0, le=1)
    hierarchy_context_bonus: float = Field(default=0.06, ge=0, le=1)

    @field_validator("experiment2_ranking_weights")
    @classmethod
    def validate_experiment2_weights(cls, weights: dict[str, float]) -> dict[str, float]:
        expected = {"rrf", "symbol_name_match", "query_relevance", "code_importance"}
        if set(weights) != expected or any(value < 0 or value > 1 for value in weights.values()):
            raise ValueError("EXPERIMENT2_RANKING_WEIGHTS must define four values between zero and one.")
        if not any(weights.values()):
            raise ValueError("At least one Experiment 2 ranking weight must be positive.")
        return weights

    @field_validator("llm_pricing_config_id", mode="before")
    @classmethod
    def default_pricing_config_id(cls, value: str | None) -> str:
        return value.strip() if isinstance(value, str) and value.strip() else "openai-standard-2026-12-06"

    @field_validator("database_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        env_file_encoding="utf-8",
    )

settings = Settings()
