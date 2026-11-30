"""Настройки из config/app.toml. Путь можно переопределить переменной CONFIG_PATH."""

import os
import tomllib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ipcore.money import money


@dataclass(frozen=True)
class Settings:
    today: date
    seed: int
    daily_limit: Decimal
    anomaly_threshold: Decimal
    anomaly_min_history: int
    token_ttl_seconds: int
    tax_next_due: date | None = None
    llm_provider: str = "scripted"      # scripted | openai (любой OpenAI-совместимый API)
    llm_base_url: str = ""
    llm_model: str = ""
    llm_max_steps: int = 8


def _find_config() -> Path:
    env = os.environ.get("CONFIG_PATH")
    if env:
        return Path(env)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "app.toml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("не найден config/app.toml; задайте CONFIG_PATH")


@lru_cache
def load_settings() -> Settings:
    with _find_config().open("rb") as f:
        raw = tomllib.load(f)
    llm = raw.get("llm", {})
    return Settings(
        today=date.fromisoformat(raw["demo"]["today"]),
        seed=int(raw["demo"]["seed"]),
        daily_limit=money(raw["limits"]["daily_limit"]),
        anomaly_threshold=Decimal(raw["anomaly"]["threshold"]),
        anomaly_min_history=int(raw["anomaly"]["min_history"]),
        token_ttl_seconds=int(raw["bank"]["token_ttl_seconds"]),
        tax_next_due=date.fromisoformat(raw["tax"]["next_due"]) if raw.get("tax", {}).get("next_due") else None,
        llm_provider=os.environ.get("LLM_PROVIDER") or llm.get("provider", "scripted"),
        llm_base_url=os.environ.get("LLM_BASE_URL") or llm.get("base_url", ""),
        llm_model=os.environ.get("LLM_MODEL") or llm.get("model", ""),
        llm_max_steps=int(llm.get("max_steps", 8)),
    )
