from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Code Review Assistant"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://reviewer:reviewer_dev_password@postgres:5432/code_review"
    redis_url: str = "redis://redis:6379/0"

    github_app_id: str = ""
    github_private_key_path: str = "/run/secrets/github_app_private_key"
    github_webhook_secret: str = ""
    github_api_url: str = "https://api.github.com"

    # Phase 1 deterministic marker. It is not a vulnerability detector.
    test_marker: str = "AI_REVIEW_TEST"

    # Phase 2 indexing and retrieval configuration.
    api_access_token: str = ""
    embedding_provider: Literal["hashing", "openai"] = "hashing"
    embedding_dimensions: int = 1536
    openai_api_key: str = ""
    openai_embedding_model: str = "text-embedding-3-small"
    index_max_file_bytes: int = 500_000
    index_max_repo_files: int = 10_000
    ast_chunk_max_chars: int = 12_000

    # Phase 3 multi-pass review. Outbound LLM review is opt-in so Phase 1/2
    # continue to work without sending repository source to an external service.
    review_llm_provider: Literal["disabled", "openai"] = "disabled"
    review_llm_base_url: str = "https://api.openai.com/v1"
    review_llm_model: str = "gpt-4.1-mini"
    review_llm_timeout_seconds: float = 60.0
    review_llm_max_output_tokens: int = 6000
    review_min_confidence: float = 0.65
    review_max_files_per_pr: int = 20
    review_max_file_chars: int = 9000
    review_max_context_chars: int = 36000
    review_rag_context_limit: int = 5
    review_max_comments_per_pr: int = 25

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
