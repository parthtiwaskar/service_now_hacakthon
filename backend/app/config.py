"""Environment configuration. Secrets come only from environment variables or .env."""
from __future__ import annotations

import secrets
from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True)

    app_mode: str = "mock"  # mock | live
    session_secret: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    frontend_base_url: str = "http://localhost:5173"
    demo_today: date | None = None
    # Student messages allowed: from one address in a minute, and from everyone in a day. 0 turns a limit off.
    rate_limit_per_minute: int = 10
    rate_limit_per_day: int = 150

    llm_provider: str = ""
    retriever_provider: str = ""
    graph_provider: str = ""
    store_provider: str = ""
    automation_provider: str = ""

    sqlite_path: str = str(ROOT / "backend" / "var" / "demo.sqlite3")

    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model_main: str = "openai/gpt-oss-120b"
    groq_model_fast: str = "openai/gpt-oss-20b"
    groq_timeout: float = 20.0

    pinecone_api_key: str = ""
    pinecone_index: str = "student-triage-policies"
    pinecone_namespace: str = "synthetic-policies"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    pinecone_embed_model: str = "llama-text-embed-v2"
    pinecone_embed_dimension: int = 1024
    pinecone_sparse_model: str = "pinecone-sparse-english-v0"
    pinecone_rerank_model: str = "bge-reranker-v2-m3"
    pinecone_timeout: float = 8.0
    rerank_min_score: float | None = None  # provisional; calibrate on a labelled test set

    neo4j_uri: str = ""
    # Neo4j Aura's downloaded credentials file calls this NEO4J_USERNAME.
    neo4j_user: str = Field("neo4j", validation_alias=AliasChoices("neo4j_user", "neo4j_username"))
    neo4j_password: str = ""
    neo4j_database: str = "neo4j"
    neo4j_timeout: float = 5.0

    supabase_db_url: str = ""

    n8n_base_url: str = ""
    n8n_webhook_secret: str = ""
    n8n_timeout: float = 30.0
    email_recipient_override: str = ""
    allowed_email_domains: str = "demo.example,students.demo.example"

    def provider(self, name: str) -> str:
        live = {
            "llm": "groq",
            "retriever": "pinecone",
            "graph": "neo4j",
            "store": "supabase",
            "automation": "n8n",
        }
        explicit = getattr(self, f"{name}_provider")
        value = explicit or (live[name] if self.app_mode == "live" else "mock")
        if name == "store" and value == "mock":
            value = "sqlite"
        allowed = {live[name], "sqlite" if name == "store" else "mock"}
        if value not in allowed:
            raise RuntimeError(f"{name.upper()}_PROVIDER must be one of {sorted(allowed)}, got {value!r}")
        return value

    def providers(self) -> dict[str, str]:
        return {n: self.provider(n) for n in ("llm", "retriever", "graph", "store", "automation")}

    def check(self) -> None:
        """Fail fast when a live provider is selected without its settings."""
        needed = {
            ("llm", "groq"): ["groq_api_key"],
            ("retriever", "pinecone"): ["pinecone_api_key"],
            ("graph", "neo4j"): ["neo4j_uri", "neo4j_password"],
            ("store", "supabase"): ["supabase_db_url"],
            ("automation", "n8n"): ["n8n_base_url", "n8n_webhook_secret"],
        }
        missing = [
            key.upper()
            for (name, provider), keys in needed.items()
            if self.provider(name) == provider
            for key in keys
            if not getattr(self, key)
        ]
        if self.app_mode == "live" and not self.session_secret:
            missing.append("SESSION_SECRET")
        if missing:
            raise RuntimeError("Missing environment variables: " + ", ".join(missing))
        if not self.session_secret:
            self.session_secret = secrets.token_hex(32)

    def today(self) -> date:
        return self.demo_today or date.today()


@lru_cache
def get_settings() -> Settings:
    return Settings()
