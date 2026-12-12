"""Application settings.

pydantic-settings reads values from environment variables (and an optional `.env`
file in development). Secrets are typed as `SecretStr`, so printing or logging the
settings object shows `**********` instead of the value.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    # Public API connects with a read-only role. Jobs and admin triggers need write access.
    database_url: SecretStr = SecretStr("postgresql://localhost:5432/newspulse")
    database_url_rw: SecretStr | None = None

    # Comma-separated list in the environment, e.g. "https://a.example,https://b.example"
    cors_origins: str = "http://localhost:5173"

    admin_token: SecretStr | None = None

    # AI configuration
    llm_base_url: str | None = None  # OpenAI-compatible endpoint (local llama-server or external)
    llm_api_key: SecretStr | None = None
    llm_model: str = "local-model"
    llm_timeout_seconds: float = 180.0
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    enable_query_embeddings: bool = False  # load the ONNX embedder inside the API process

    # Collection
    user_agent: str = (
        "NewsPulseAI/1.0 (+https://github.com/GiorgiSurmanidzee/newspulse-ai; media monitoring)"
    )
    http_timeout_seconds: float = 20.0
    per_host_min_interval_seconds: float = 1.0
    max_items_per_source: int = 25
    lead_text_chars: int = 1500

    # Processing
    process_batch_size: int = 40
    # Stop claiming new articles after this many seconds (CI job timeout is 25 min).
    processing_time_budget_seconds: int = 900
    max_processing_attempts: int = 3
    stale_processing_minutes: int = 30

    # Public rate limits (slowapi syntax)
    rate_limit_default: str = "120/minute"
    rate_limit_ai_search: str = "10/minute"

    log_level: str = "INFO"

    @field_validator("cors_origins")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def write_database_url(self) -> SecretStr:
        """URL used by jobs: the RW role if configured, otherwise the main URL (local dev)."""
        return self.database_url_rw or self.database_url

    admin_enabled_flag: bool = Field(default=True, description="Kill switch for admin routes")

    @property
    def admin_enabled(self) -> bool:
        return bool(self.admin_enabled_flag and self.admin_token and self.database_url_rw)


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance (one per process).

    `lru_cache` on a zero-argument function is the idiomatic Python singleton.
    Tests can call `get_settings.cache_clear()` after changing env vars.
    """
    return Settings()
