"""Application settings, loaded from environment variables / .env."""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT_DIR / 'data' / 'smsf_auditor.db'}"
    storage_dir: Path = ROOT_DIR / "data" / "uploads"

    llm_provider: str = "offline"  # offline | ollama (fund data never leaves this Mac)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma4:e4b-it-qat"
    ollama_keep_alive: str = "30m"  # how long the model stays loaded after the last request
    # Explanations requested at once. Ollama on a 16 GB M1 serves about one at a time well.
    llm_concurrency: int = 2
    llm_timeout_seconds: float = 120.0
    # Claude: released regulatory / general research material only, never fund data (D2, D6).
    # Off until enabled, a model is named and a monthly token limit is set. No model or price is
    # assumed here: check the current model ids and prices with Anthropic and set them yourself.
    claude_enabled: bool = False
    claude_model: str = ""  # used for every task unless a task has its own below
    claude_model_research: str = ""  # questions over the bundled regulatory corpus
    claude_model_summary: str = ""  # summaries of regulatory text the auditor releases
    claude_max_input_tokens: int = 20_000  # per request (estimated locally before sending)
    claude_max_output_tokens: int = 1_500  # per request
    claude_monthly_token_limit: int = 0  # input + output; 0 = nothing may be sent
    claude_price_input_per_mtok: float | None = None  # optional, for cost tracking
    claude_price_output_per_mtok: float | None = None
    claude_monthly_budget: float | None = None  # optional, same currency as the prices
    claude_timeout_seconds: float = 60.0

    @field_validator("claude_price_input_per_mtok", "claude_price_output_per_mtok", "claude_monthly_budget",
                     mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v
    # Generate AI explanations during a test run. Off: explain each finding when it is opened.
    explain_on_run: bool = True

    knowledge_dir: Path = ROOT_DIR / "knowledge"
    # The firm's Excel templates, if any: <kind>.xlsx (working-papers, findings-register, financial-schedules).
    excel_template_dir: Path = ROOT_DIR / "templates" / "excel"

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
