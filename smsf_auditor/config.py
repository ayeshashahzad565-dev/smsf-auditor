"""Application settings, loaded from environment variables / .env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT_DIR / 'data' / 'smsf_auditor.db'}"
    storage_dir: Path = ROOT_DIR / "data" / "uploads"

    llm_provider: str = "offline"  # offline | ollama | gemini | groq (cloud: synthetic funds only)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma4:e4b-it-qat"
    ollama_keep_alive: str = "30m"  # how long the model stays loaded after the last request
    # Explanations requested at once. Ollama on a 16 GB M1 serves about one at a time well.
    llm_concurrency: int = 2
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    llm_timeout_seconds: float = 120.0
    # Generate AI explanations during a test run. Off: explain each finding when it is opened.
    explain_on_run: bool = True

    rag_backend: str = "bm25"  # bm25 | chroma
    chroma_dir: Path = ROOT_DIR / "data" / "chroma"
    knowledge_dir: Path = ROOT_DIR / "knowledge"

    # Encrypted backups (age). Only the public key (recipients file) is kept on this Mac.
    backup_dir: Path = Path.home() / "SMSF-Auditor-Backups"
    # Extra destinations, e.g. an encrypted external drive: "/Volumes/SMSF-Backup" (":"-separated).
    backup_copy_dirs: str = ""
    backup_config_dir: Path = ROOT_DIR / "config"
    backup_keep_daily: int = 30
    backup_keep_monthly: int = 12
    backup_max_age_hours: int = 24
    backup_offsite_warn_days: int = 7
    backup_drill_warn_days: int = 90

    # Tolerance (AUD) under which a reconciliation difference is treated as rounding.
    reconciliation_tolerance: float = 1.00


@lru_cache
def get_settings() -> Settings:
    return Settings()
