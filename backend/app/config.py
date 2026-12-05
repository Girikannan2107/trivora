"""Application configuration for Project Echo (TRIVORA 2026)."""

from functools import lru_cache
import re
from typing import List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_NAME: str = "Project Echo — Institutional Memory & Déjà Vu System"
    APP_ENV: str = "development"
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,*"
    AUTO_SEED_DEMO: bool = True

    # 1. Supabase (PostgreSQL + pgvector)
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_SECRET_KEY: str = ""
    SUPABASE_PUBLISHABLE_KEY: str = ""
    SUPABASE_JWKS_URL: str = ""
    DATABASE_URL: str = ""

    @property
    def effective_supabase_key(self) -> str:
        return self.SUPABASE_SECRET_KEY or self.SUPABASE_SERVICE_KEY

    @field_validator("SUPABASE_URL", mode="before")
    @classmethod
    def normalize_supabase_url(cls, value: str) -> str:
        val = (value or "").strip().rstrip("/")
        match = re.match(r"^https?://supabase\.com/dashboard/project/([a-z0-9-]+)", val, flags=re.IGNORECASE)
        if match:
            return f"https://{match.group(1)}.supabase.co"
        return val

    # 2. Indian Language Translator API (Sarvam / Bhashini / Google)
    TRANSLATOR_PROVIDER: str = "sarvam"  # sarvam | bhashini | google | custom
    TRANSLATOR_API_URL: str = ""
    TRANSLATOR_API_KEY: str = ""
    TRANSLATOR_USER_ID: str = ""  # Optional for Bhashini ULCA
    MURIL_API_KEY: str = ""  # Optional HuggingFace token for google/muril-base-cased

    # 3. Gemma 4 LLM API (Google AI Studio / OpenRouter / HuggingFace / vLLM)
    GEMMA_PROVIDER: str = "openai_compatible"  # google_ai_studio | openai_compatible
    GEMMA_API_URL: str = ""
    GEMMA_API_KEY: str = ""
    GEMMA_MODEL_NAME: str = "gemma-4-27b-it"

    # 4. Embedding Model API (768-dim vector)
    EMBEDDING_PROVIDER: str = "openai_compatible"  # google_ai_studio | openai_compatible | huggingface | local
    EMBEDDING_API_URL: str = ""
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_MODEL_NAME: str = "gemini-embedding-001"
    EMBEDDING_DIM: int = 768

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    def connector_status(self) -> dict[str, dict[str, object]]:
        return {
            "supabase": {
                "configured": bool(self.SUPABASE_URL and self.effective_supabase_key) or bool(self.DATABASE_URL),
                "mode": "live" if ((self.SUPABASE_URL and self.effective_supabase_key) or self.DATABASE_URL) else "in_memory_stub",
            },
            "local_ocr": {
                "configured": True,
                "engine": "rapidocr_onnxruntime",
                "mode": "local",
            },
            "translator": {
                "configured": bool(self.TRANSLATOR_API_URL and self.TRANSLATOR_API_KEY),
                "provider": self.TRANSLATOR_PROVIDER,
                "mode": "live" if (self.TRANSLATOR_API_URL and self.TRANSLATOR_API_KEY) else "stub",
            },
            "gemma4": {
                "configured": bool(self.GEMMA_API_URL and self.GEMMA_API_KEY),
                "model": self.GEMMA_MODEL_NAME,
                "mode": "live" if (self.GEMMA_API_URL and self.GEMMA_API_KEY) else "stub",
            },
            "embeddings": {
                "configured": bool(self.EMBEDDING_API_URL and self.EMBEDDING_API_KEY),
                "model": self.EMBEDDING_MODEL_NAME,
                "dim": self.EMBEDDING_DIM,
                "mode": "live" if (self.EMBEDDING_API_URL and self.EMBEDDING_API_KEY) else "deterministic_768_stub",
            },
        }


@lru_cache()
def get_settings() -> Settings:
    return Settings()
