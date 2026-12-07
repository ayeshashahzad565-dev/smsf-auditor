"""Application settings, loaded from environment variables / .env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT_DIR / 'data' / 'smsf_auditor.db'}"
    storage_dir: Path = ROOT_DIR / "data" / "uploads"

    llm_provider: str = "offline"  # offline | gemini | groq
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    llm_timeout_seconds: float = 60.0
    llm_approved_for_client_data: bool = False

    rag_backend: str = "bm25"  # bm25 | chroma
    chroma_dir: Path = ROOT_DIR / "data" / "chroma"
    knowledge_dir: Path = ROOT_DIR / "knowledge"

    # Tolerance (AUD) under which a reconciliation difference is treated as rounding.
    reconciliation_tolerance: float = 1.00


@lru_cache
def get_settings() -> Settings:
    return Settings()
