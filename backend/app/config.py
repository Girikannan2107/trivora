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

VERSION = "3.1.0"


def _default_database_url() -> str:
    # Serverless hosts (Vercel) only allow writes under /tmp, and wipe it on restart.
    if os.environ.get("VERCEL"):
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

    # Persistence: any SQLAlchemy URL. Postgres (Supabase, Neon) for a shared
    # deployment; SQLite otherwise.
    DATABASE_URL: str = ""
    # Names the Vercel database integrations (Supabase, Neon / Vercel Postgres) set automatically
    POSTGRES_URL: str = ""
    POSTGRES_URL_NON_POOLING: str = ""
    # Vercel without Postgres: every function has its own temporary SQLite file, so data and sign-ins
    # are lost or differ between requests. Allowed only when this is set (quick throw-away demos).
    ALLOW_EPHEMERAL_DB: bool = False
    # Connections each server process may hold. On Vercel every function instance has its own pool, and a
    # Supabase *session* pooler allows only a few clients in total, so the pool is small there.
    DB_POOL_SIZE: int = 2
    DB_MAX_OVERFLOW: int = 3
    DB_CONNECT_TIMEOUT: int = 10  # seconds; an unreachable database fails fast instead of using the 60 s limit

    # Sessions. SESSION_SECRET (or the older JWT_SECRET) must be set in production.
    SESSION_SECRET: str = ""
    JWT_SECRET: str = ""
    TOKEN_HOURS: int = 12
    COOKIE_SECURE: bool = False

    # Upload limits
    MAX_UPLOAD_MB: int = 4
    # Seconds of reading and embedding one request may spend on an upload before it saves its progress and
    # continues in the next request. 0 = automatic: 30 s on Vercel (its limit is 60 s), no limit elsewhere.
    INGEST_BUDGET_S: float = 0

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

    # Run tracking: always recorded in Echo's own database. Mirrored to an MLflow tracking server when set.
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
        url = (self.DATABASE_URL or self.POSTGRES_URL or self.POSTGRES_URL_NON_POOLING or "").strip()
        if not url:
            return _default_database_url()
        url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)
        if "?" in url:  # integrations add options libpq rejects (e.g. supa=…, pgbouncer=true)
            base, _, query = url.partition("?")
            keep = [kv for kv in query.split("&") if kv and kv.split("=", 1)[0].lower() not in
                    {"supa", "pgbouncer", "schema", "connection_limit", "pool_timeout", "statement_cache_size"}]
            url = base + ("?" + "&".join(keep) if keep else "")
        return url

    @property
    def on_vercel(self) -> bool:
        return bool(os.environ.get("VERCEL"))

    @property
    def is_production(self) -> bool:
        """APP_ENV=production, or any public Vercel deployment (production or preview)."""
        return self.APP_ENV == "production" or os.environ.get("VERCEL_ENV", "") in ("production", "preview")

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



@lru_cache()
def get_settings() -> Settings:
    return Settings()
