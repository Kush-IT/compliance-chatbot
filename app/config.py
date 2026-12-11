"""Settings, read from environment variables with laptop-friendly defaults."""
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    ollama_url: str = field(default_factory=lambda: os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "llama3.2:3b"))
    embed_model: str = field(default_factory=lambda: os.getenv("EMBED_MODEL", "bge-m3"))
    dataset_dir: Path = field(default_factory=lambda: Path(os.getenv("DATASET_DIR", r"D:\compliance-dataset")))
    num_ctx: int = field(default_factory=lambda: int(os.getenv("NUM_CTX", "4096")))
    # SQLite by default; set DATABASE_URL to postgresql+psycopg://user:pass@localhost/compliance for PostgreSQL.
    database_url: str = field(default_factory=lambda: os.getenv(
        "DATABASE_URL", f"sqlite:///{(REPO_DIR / 'data' / 'facts.db').as_posix()}"))
    register_path: Path = field(default_factory=lambda: Path(os.getenv(
        "REGISTER_PATH", str(REPO_DIR / "data" / "register" / "register.xlsx"))))

    knowledge_dir: Path = field(default_factory=lambda: Path(os.getenv(
        "KNOWLEDGE_DIR", str(REPO_DIR / "data" / "knowledge" / "Compliance Dataset Final" / "docs"))))
    chroma_dir: Path = field(default_factory=lambda: Path(os.getenv("CHROMA_DIR", str(REPO_DIR / "data" / "chroma"))))
    top_k: int = field(default_factory=lambda: int(os.getenv("TOP_K", "3")))

    # Live fallback to official government websites (Brave Search API). Off when no key is set.
    brave_api_key: str = field(default_factory=lambda: os.getenv("BRAVE_API_KEY", ""))
    web_fallback: bool = field(default_factory=lambda: os.getenv("WEB_FALLBACK", "1") == "1")
    laws: bool = field(default_factory=lambda: os.getenv("LAWS", "1") != "0")  # search Acts/Rules (python -m app.laws.index)


settings = Settings()
