"""Application settings, read from environment variables or a `.env` file.

See docs/architecture.md §9.1. Invalid values fail at startup with a message
naming the setting (docs/edgecase.md S-02, S-05).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM (Groq) ---
    # Read from .env or the environment. Without a key the app still runs and
    # serves template recommendations (edgecase S-03).
    GROQ_API_KEY: SecretStr | None = None
    LLM_MODEL: str = "openai/gpt-oss-120b"
    # Sent only when set. gpt-oss models accept "low" / "medium" / "high";
    # set it empty for models without reasoning controls.
    LLM_REASONING_EFFORT: str | None = "low"
    LLM_TEMPERATURE: float = Field(0.2, ge=0, le=2)
    LLM_TIMEOUT_S: float = Field(30.0, gt=0)
    # Includes the model's reasoning tokens, so leave headroom above the ~1k-token answer.
    LLM_MAX_TOKENS: int = Field(4000, ge=500, le=32000)
    # SDK retries. On a rate limit the SDK waits for Groq's retry-after, which can be
    # close to a minute, so the default is to fall back to templates immediately.
    LLM_MAX_RETRIES: int = Field(0, ge=0, le=5)
    ENABLE_LLM: bool = True

    # --- Retrieval ---
    MAX_CANDIDATES: int = Field(15, ge=1, le=100)
    # Upper bounds (inclusive, ₹ for two) of the "low" and "medium" tiers.
    # Anything above the second value is "high". See architecture.md §3.3.
    BUDGET_THRESHOLDS: tuple[int, int] = (300, 600)

    # --- Data ---
    DATA_PATH: Path = PROJECT_ROOT / "data" / "processed" / "restaurants.parquet"
    META_PATH: Path = PROJECT_ROOT / "data" / "processed" / "meta.json"

    # --- API ---
    # Browser origins allowed to call the API (the React app in web/: Vite dev server and
    # `npm run preview`). JSON list in .env. In development the dev server proxies /api, so
    # this matters only when the app calls the API directly (VITE_API_BASE_URL).
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    # Request bodies above this size are rejected with 413 before parsing (edgecase A-05).
    MAX_BODY_BYTES: int = Field(16_384, ge=1_024, le=1_048_576)

    # --- Ops ---
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("BUDGET_THRESHOLDS")
    @classmethod
    def _check_thresholds(cls, value: tuple[int, int]) -> tuple[int, int]:
        low_max, medium_max = value
        if low_max <= 0 or medium_max <= 0:
            raise ValueError("BUDGET_THRESHOLDS must be positive")
        if low_max >= medium_max:
            raise ValueError("BUDGET_THRESHOLDS must be increasing: (low_max, medium_max)")
        return value

    @field_validator("GROQ_API_KEY", "LLM_REASONING_EFFORT", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings (loaded once)."""
    return Settings()
