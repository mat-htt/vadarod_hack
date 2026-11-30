import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database: Path = Path("data/bank.sqlite3")
    audit: Path = Path("data/audit.jsonl")
    provider: str = "auto"
    openai_key: str = ""
    model: str = "gpt-4o"
    routine_model: str = "gpt-4o-mini"
    ollama_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5:7b"

    @classmethod
    def from_env(cls):
        database = os.getenv("DATABASE_URL", "sqlite:///data/bank.sqlite3")
        if not database.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must be a file-backed sqlite:/// URL")
        return cls(
            database=Path(database.removeprefix("sqlite:///")),
            audit=Path(os.getenv("AUDIT_LOG_PATH", "data/audit.jsonl")),
            provider=os.getenv("LLM_PROVIDER", "auto"),
            openai_key=os.getenv("OPENAI_API_KEY", ""),
            model=os.getenv("OPENAI_MODEL", "gpt-4o"),
            routine_model=os.getenv("OPENAI_ROUTINE_MODEL", "gpt-4o-mini"),
            ollama_url=os.getenv("OLLAMA_URL", "http://ollama:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"),
        )
