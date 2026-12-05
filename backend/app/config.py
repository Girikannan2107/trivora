"""Configuration for Echo — the incubation hub's organisational memory.

Every value comes from the environment (or a local ``.env`` that is never committed).
Nothing here holds a secret by default.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import List

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VERSION = "3.0.0"


def _default_database_url() -> str:
    # Serverless hosts (Vercel, Databricks Apps) only allow writes under /tmp, and wipe it on restart.
    if os.environ.get("VERCEL") or os.environ.get("DATABRICKS_APP_NAME"):
        return "sqlite:////tmp/echo.db"
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return "sqlite:///" + os.path.join(here, "echo.db")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _clean_env(cls, data):
        """Hosting dashboards make it easy to save "true " or "\"postgres://…\"" or an empty number.
        Strip spaces and wrapping quotes, and treat an empty value as "use the default" instead of
        failing at import (which takes the whole app down)."""
        if not isinstance(data, dict):
            return data
        out = {}
        for k, v in data.items():
            if isinstance(v, str):
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1].strip()
                if v == "":
                    field = cls.model_fields.get(k) or cls.model_fields.get(str(k).upper())
                    if field is not None and field.annotation is not str:
                        continue
            out[k] = v
        return out

    APP_NAME: str = "Echo"
    ORG_NAME: str = "Incubation Hub"
    ORG_UNIT: str = "College Incubation Centre · Organisational Memory"
    APP_ENV: str = "development"
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"
    AUTO_SEED_DEMO: bool = True
    SHOW_DEMO_LOGINS: bool = True
    DEMO_PASSWORD: str = "echo2026"

    # Persistence: any SQLAlchemy URL. Postgres (Supabase, Neon, Databricks Lakebase) for a shared
    # deployment; SQLite otherwise.
    DATABASE_URL: str = ""

    # Sessions. SESSION_SECRET (or the older JWT_SECRET) must be set in production.
    SESSION_SECRET: str = ""
    JWT_SECRET: str = ""
    TOKEN_HOURS: int = 12
    COOKIE_SECURE: bool = False

    # Upload limits
    MAX_UPLOAD_MB: int = 4

    # LLM — any OpenAI-compatible chat endpoint (Gemma through Google AI Studio by default)
    GEMMA_PROVIDER: str = "openai_compatible"
    GEMMA_API_URL: str = ""
    GEMMA_API_KEY: str = ""
    GEMMA_MODEL_NAME: str = "gemma-4-31b-it"
    LLM_INPUT_COST_PER_MTOK: float = 0.0
    LLM_OUTPUT_COST_PER_MTOK: float = 0.0
    ECHO_SPEND_CAP_USD: float = 5.0

    # Embeddings: google_ai_studio (native Gemini batchEmbedContents) | openai_compatible | hashing
    EMBEDDING_PROVIDER: str = "google_ai_studio"
    EMBEDDING_API_URL: str = ""
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_MODEL_NAME: str = "gemini-embedding-001"
    EMBEDDING_DIM: int = 768

    # Indian-language translator (sarvam | bhashini | google)
    TRANSLATOR_PROVIDER: str = "sarvam"
    TRANSLATOR_API_URL: str = ""
    TRANSLATOR_API_KEY: str = ""
    TRANSLATOR_USER_ID: str = ""

    # Run tracking: always recorded in Echo's own database. Mirrored to MLflow when set; the value
    # "databricks" uses the workspace's managed MLflow with the app's own service principal.
    MLFLOW_TRACKING_URI: str = ""
    MLFLOW_TRACKING_TOKEN: str = ""
    MLFLOW_TRACKING_USERNAME: str = ""
    MLFLOW_TRACKING_PASSWORD: str = ""
    MLFLOW_EXPERIMENT_PREFIX: str = "echo"

    @field_validator("MLFLOW_TRACKING_URI", "GEMMA_API_URL", "EMBEDDING_API_URL", "TRANSLATOR_API_URL", mode="before")
    @classmethod
    def _strip(cls, value: str) -> str:
        return (value or "").strip().rstrip("/")

    @property
    def database_url(self) -> str:
        url = (self.DATABASE_URL or "").strip()
        if not url:
            return _default_database_url()
        return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)

    @property
    def is_ephemeral_store(self) -> bool:
        return self.database_url.startswith("sqlite:////tmp")

    @property
    def session_secret(self) -> str:
        return self.SESSION_SECRET or self.JWT_SECRET or "echo-development-secret-change-me"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip() and o.strip() != "*"]

    @property
    def llm_configured(self) -> bool:
        return bool(self.GEMMA_API_URL and self.GEMMA_API_KEY)

    @property
    def embeddings_configured(self) -> bool:
        return bool(self.EMBEDDING_API_KEY) and self.EMBEDDING_PROVIDER != "hashing"

    @property
    def translator_configured(self) -> bool:
        return bool(self.TRANSLATOR_API_URL and self.TRANSLATOR_API_KEY)

    @property
    def on_databricks(self) -> bool:
        return bool(os.environ.get("DATABRICKS_APP_NAME"))


@lru_cache()
def get_settings() -> Settings:
    return Settings()
