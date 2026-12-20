"""All settings. Override any of them in .env by upper-case name (see .env.example)."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LitError(RuntimeError):
    """An expected failure with a message worth showing to the user."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://lit:lit@localhost:5433/litradar"

    # Claude answers questions (`lit ask`, paid)
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"

    # A local Ollama model writes summaries (free)
    ollama_url: str = "http://localhost:11434"
    summary_model: str = "qwen3:14b"
    summary_max_chars: int = 70_000      # ~17k tokens; longer papers are cut here

    pdf_dir: Path = Path("pdfs")         # saved papers, for the viewer

    # Search
    sim_floor: float = 0.55              # bge-small: unrelated text ~0.45, relevant 0.7+
    quote_match_threshold: int = 85      # fuzzy match, 0-100

    # Fetching new papers. The Profile page replaces the categories, daily_papers and
    # daily_lookback_days once it is saved.
    arxiv_categories: list[str] = [
        "q-bio.BM", "q-bio.GN", "q-bio.MN", "q-bio.QM", "q-bio.NC",
        "cs.LG", "cs.AI", "cs.CL", "stat.ML", "cs.SE",
    ]
    ingest_every_days: float = 2
    ingest_limit: int = 2000

    # `lit daily`
    daily_papers: int = 15
    daily_lookback_days: float = 5       # arXiv lists papers days after they were submitted
    daily_fetch_limit: int = 10_000      # ~500 abstracts a weekday; a safety stop


@lru_cache
def settings() -> Settings:
    return Settings()
