"""Configuration for TRIVORA — Incubation Hub Knowledge & Institutional Memory."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VERSION = "2.0.0"


def _default_database_url() -> str:
    # Vercel's filesystem is read-only except /tmp; locally keep the file next to the backend.
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/trivora.db"
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return "sqlite:///" + os.path.join(here, "trivora.db")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "TRIVORA"
    ORG_NAME: str = "Incubation Hub"
    ORG_UNIT: str = "Cohort Knowledge & Institutional Memory"
    APP_ENV: str = "development"
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"
    AUTO_SEED_DEMO: bool = True

    # Persistence: any SQLAlchemy URL. Postgres (Supabase / Neon / Vercel Postgres) for a
    # shared deployment, SQLite otherwise.
    DATABASE_URL: str = ""

    # Sign-in tokens. Set JWT_SECRET in production so every serverless instance agrees.
    JWT_SECRET: str = ""
    TOKEN_HOURS: int = 12

    # Indian-language translator (sarvam | bhashini | google | custom)
    TRANSLATOR_PROVIDER: str = "sarvam"
    TRANSLATOR_API_URL: str = ""
    TRANSLATOR_API_KEY: str = ""
    TRANSLATOR_USER_ID: str = ""

    # Gemma LLM (google_ai_studio | openai_compatible)
    GEMMA_PROVIDER: str = "openai_compatible"
    GEMMA_API_URL: str = ""
    GEMMA_API_KEY: str = ""
    GEMMA_MODEL_NAME: str = "gemma-4-27b-it"

    # Embeddings (google_ai_studio | openai_compatible | huggingface)
    EMBEDDING_PROVIDER: str = "openai_compatible"
    EMBEDDING_API_URL: str = ""
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_MODEL_NAME: str = "gemini-embedding-001"
    EMBEDDING_DIM: int = 768

    # Experiment tracking: runs are always recorded in TRIVORA's own database; when an
    # MLflow tracking server is given they are mirrored there through its REST API.
    MLFLOW_TRACKING_URI: str = ""
    MLFLOW_TRACKING_TOKEN: str = ""
    MLFLOW_TRACKING_USERNAME: str = ""
    MLFLOW_TRACKING_PASSWORD: str = ""
    MLFLOW_EXPERIMENT_PREFIX: str = "trivora"

    @field_validator("MLFLOW_TRACKING_URI", "GEMMA_API_URL", "EMBEDDING_API_URL", "TRANSLATOR_API_URL", mode="before")
    @classmethod
    def _strip(cls, value: str) -> str:
        return (value or "").strip().rstrip("/")

    @property
    def database_url(self) -> str:
        url = (self.DATABASE_URL or "").strip()
        if not url:
            return _default_database_url()
        # SQLAlchemy needs an explicit driver for psycopg 3.
        url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)
        return url

    @property
    def is_ephemeral_store(self) -> bool:
        return self.database_url.startswith("sqlite:////tmp")

    @property
    def jwt_secret(self) -> str:
        return self.JWT_SECRET or "trivora-development-secret-change-me"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip() and o.strip() != "*"]

    @property
    def llm_configured(self) -> bool:
        return bool(self.GEMMA_API_URL and self.GEMMA_API_KEY)

    @property
    def embeddings_configured(self) -> bool:
        return bool(self.EMBEDDING_API_URL and self.EMBEDDING_API_KEY)

    @property
    def translator_configured(self) -> bool:
        return bool(self.TRANSLATOR_API_URL and self.TRANSLATOR_API_KEY)


@lru_cache()
def get_settings() -> Settings:
    return Settings()
