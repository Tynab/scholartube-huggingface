from __future__ import annotations

import logging
import secrets
from functools import lru_cache
from typing import Any
from urllib.parse import quote_plus

from pydantic import Field, PrivateAttr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_ENVIRONMENTS = {"development", "dev", "local", "test"}
INSECURE_SECRET_KEYS = {"", "dev-scholar-tube-edu-change-me", "change-me-in-production"}
MIN_SECRET_KEY_LENGTH = 32

logger = logging.getLogger(__name__)


def _split_csv(value: str | None) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    app_name: str = Field(default="ScholarTube Edu — Hugging Face", alias="APP_NAME")
    # Production unless told otherwise: a forgotten ENVIRONMENT must not turn on demo accounts or a
    # placeholder SECRET_KEY. Local setups set ENVIRONMENT=development (see .env.example).
    environment: str = Field(default="production", alias="ENVIRONMENT")
    backend_cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="BACKEND_CORS_ORIGINS",
    )
    secret_key: str = Field(default="dev-scholar-tube-edu-change-me", alias="SECRET_KEY")
    access_token_expire_minutes: int = Field(default=1440, ge=5, alias="ACCESS_TOKEN_EXPIRE_MINUTES")

    # Demo accounts use a public password, so they are only created in local environments
    # unless SEED_DEMO_DATA is set explicitly.
    seed_demo_data: bool | None = Field(default=None, alias="SEED_DEMO_DATA")
    db_auto_migrate: bool = Field(default=True, alias="DB_AUTO_MIGRATE")

    login_max_attempts: int = Field(default=10, ge=1, alias="LOGIN_MAX_ATTEMPTS")
    login_window_minutes: int = Field(default=15, ge=1, alias="LOGIN_WINDOW_MINUTES")
    # Failed sign-ins per client IP across all emails (password spraying).
    login_max_attempts_per_ip: int = Field(default=50, ge=1, alias="LOGIN_MAX_ATTEMPTS_PER_IP")
    register_max_per_hour: int = Field(default=10, ge=1, alias="REGISTER_MAX_PER_HOUR")
    ai_requests_per_hour: int = Field(default=30, ge=1, alias="AI_REQUESTS_PER_HOUR")
    # Budget for the whole server, so many accounts together cannot run up the Hugging Face bill.
    ai_global_requests_per_hour: int = Field(default=300, ge=1, alias="AI_GLOBAL_REQUESTS_PER_HOUR")
    # AI generations running at the same time in one API process; more get 503 "busy".
    ai_max_parallel_requests: int = Field(default=4, ge=1, le=64, alias="AI_MAX_PARALLEL_REQUESTS")

    # Hugging Face is the only AI provider in this edition.
    hf_token: str | None = Field(default=None, alias="HF_TOKEN")
    hf_model: str = Field(default="Qwen/Qwen2.5-7B-Instruct", alias="HF_MODEL")
    # Extra models a client may request (comma-separated). Anything else is refused, so a client
    # cannot pick an expensive model on the operator's token.
    hf_allowed_models: str = Field(default="", alias="HF_ALLOWED_MODELS")
    hf_inference_provider: str = Field(default="auto", alias="HF_INFERENCE_PROVIDER")
    hf_max_tokens: int = Field(default=1200, ge=128, le=8192, alias="HF_MAX_TOKENS")
    # The last step writes the whole summary or study artifact, so it gets more room.
    hf_final_max_tokens: int = Field(default=4096, ge=256, le=32768, alias="HF_FINAL_MAX_TOKENS")
    # Largest transcript text sent in one map call (characters); keeps prompts inside the context window.
    hf_max_group_chars: int = Field(default=24_000, ge=2_000, le=200_000, alias="HF_MAX_GROUP_CHARS")
    hf_timeout_seconds: float = Field(default=120, gt=0, le=600, alias="HF_TIMEOUT_SECONDS")
    hf_reduce_batch_size: int = Field(default=8, ge=2, le=20, alias="HF_REDUCE_BATCH_SIZE")
    # Upper bound on first-pass (map) calls per request. Longer transcripts are merged into this
    # many consecutive groups, so the whole video is still covered.
    hf_max_map_calls: int = Field(default=24, ge=1, le=100, alias="HF_MAX_MAP_CALLS")
    hf_max_concurrency: int = Field(default=4, ge=1, le=16, alias="HF_MAX_CONCURRENCY")

    youtube_proxy_url: str | None = Field(default=None, alias="YOUTUBE_PROXY_URL")
    youtube_timeout_seconds: float = Field(default=20, gt=0, le=120, alias="YOUTUBE_TIMEOUT_SECONDS")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    # Interactive API docs (/docs, /openapi.json). Default: on in local environments only.
    enable_api_docs: bool | None = Field(default=None, alias="ENABLE_API_DOCS")

    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    db_host: str | None = Field(default=None, alias="DB_HOST")
    db_port: int = Field(default=5432, alias="DB_PORT")
    db_user: str | None = Field(default=None, alias="DB_USER")
    db_password: str | None = Field(default=None, alias="DB_PASSWORD")
    db_database: str | None = Field(default=None, alias="DB_DATABASE")
    db_ssl_mode: str | None = Field(default=None, alias="DB_SSL_MODE")
    sqlite_path: str = Field(default="./scholartube.db", alias="SQLITE_PATH")

    _ephemeral_secret: bool = PrivateAttr(default=False)

    @model_validator(mode="after")
    def _replace_placeholder_secret_locally(self) -> Settings:
        """In local environments a placeholder SECRET_KEY becomes a random per-process key.

        Nobody can then sign tokens with the key published in this repository; sessions simply end
        when the server restarts. Outside local environments `validate_runtime` refuses to start.
        """
        if self.is_local_environment and self.secret_key in INSECURE_SECRET_KEYS:
            self.secret_key = secrets.token_urlsafe(48)
            self._ephemeral_secret = True
        return self

    @property
    def is_local_environment(self) -> bool:
        return self.environment.strip().lower() in LOCAL_ENVIRONMENTS

    @property
    def secret_key_is_ephemeral(self) -> bool:
        return self._ephemeral_secret

    @property
    def api_docs_enabled(self) -> bool:
        return self.is_local_environment if self.enable_api_docs is None else self.enable_api_docs

    @property
    def should_seed_demo_data(self) -> bool:
        return self.is_local_environment if self.seed_demo_data is None else self.seed_demo_data

    def validate_runtime(self) -> None:
        """Refuse to start outside local development with a missing or placeholder SECRET_KEY."""
        if self.is_local_environment:
            return
        if self.secret_key in INSECURE_SECRET_KEYS or len(self.secret_key) < MIN_SECRET_KEY_LENGTH:
            raise RuntimeError(
                f"SECRET_KEY must be set to a random value of at least {MIN_SECRET_KEY_LENGTH} characters "
                f"when ENVIRONMENT={self.environment!r}."
            )

    @property
    def cors_origins(self) -> list[str]:
        return _split_csv(self.backend_cors_origins)

    @property
    def is_postgres_configured(self) -> bool:
        return all([self.db_host, self.db_user, self.db_password, self.db_database])

    @property
    def sqlalchemy_database_uri(self) -> str:
        if self.database_url:
            return self.database_url

        if self.is_postgres_configured:
            user = quote_plus(self.db_user or "")
            password = quote_plus(self.db_password or "")
            database = quote_plus(self.db_database or "")
            host = self.db_host or "localhost"
            url = f"postgresql+psycopg://{user}:{password}@{host}:{self.db_port}/{database}"
            if self.db_ssl_mode:
                url = f"{url}?sslmode={quote_plus(self.db_ssl_mode)}"
            return url

        return f"sqlite:///{self.sqlite_path}"

    @property
    def database_kind(self) -> str:
        return "sqlite" if self.sqlalchemy_database_uri.startswith("sqlite") else "postgres"

    @property
    def system_status(self) -> dict[str, Any]:
        return {
            "environment": self.environment,
            "database": self.database_kind,
            "ai_provider": "huggingface",
            "hf_configured": bool(self.hf_token),
            "hf_model": self.hf_model,
            "hf_allowed_models": self.allowed_models,
            "hf_inference_provider": self.hf_inference_provider,
        }

    @property
    def allowed_models(self) -> list[str]:
        """The default model plus any extra models the operator allowed."""
        return list(dict.fromkeys([self.hf_model, *_split_csv(self.hf_allowed_models)]))


@lru_cache
def get_settings() -> Settings:
    return Settings()
