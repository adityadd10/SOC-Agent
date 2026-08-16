"""Centralized settings — every config value any module needs, in one place, even
values that aren't consumed until a much later module. Declaring
`google_api_key` here in M9 rather than waiting for the Agents module (M24-M31)
to invent its own config loading means there's exactly one settings mechanism in
the whole codebase, and Module M11's `.env` setup has one file to populate against.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    app_name: str = "SOC Intelligence Platform"
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # --- PostgreSQL — system of record (docs/architecture/04-postgres-schema.md) ---
    database_url: str = Field(
        default="postgresql+asyncpg://soc_admin:soc_dev_password@localhost:5432/soc_platform",
        description="Async SQLAlchemy connection string, asyncpg driver.",
    )
    database_pool_size: int = 5
    database_echo: bool = False

    # --- Redis — cache + live-update pub/sub (docs/architecture/07-kafka-api-contract.md §2) ---
    redis_url: str = Field(default="redis://localhost:6379/0")

    # --- Kafka — wired starting the normalization worker (Modules M16-M17) ---
    kafka_bootstrap_servers: str = Field(default="localhost:9092")

    # --- Platform auth — minimal for v1 (docs/architecture/01-system-architecture.md §5) ---
    api_key: str = Field(default="dev-local-api-key")

    # --- LLM — Gemma only for v1, via Google AI Studio's Gemini API
    # (CLAUDE.md); wired starting Module M24, first live-called in Module
    # M25. `gemma_model` is separately configurable so the exact Gemma
    # variant can be changed without a code change. Default confirmed live
    # against the real API (M25) — `gemma-3-27b-it` 404s; the two models
    # actually enabled were `gemma-4-26b-a4b-it` (MoE, ~4B active params —
    # used here to stretch a free-tier quota further) and `gemma-4-31b-it`. ---
    google_api_key: str | None = Field(default=None)
    gemma_model: str = Field(default="gemma-4-26b-a4b-it")

    # --- Knowledge stores — ONLY ever read by knowledge/infrastructure
    # (Modules M21-M23). Declared here because config is centralized; importing
    # a Qdrant/Neo4j *client* outside knowledge/infrastructure is what's
    # forbidden (see pyproject.toml's import-linter contract), not knowing
    # their connection strings exist. ---
    qdrant_url: str = Field(default="http://localhost:6333")
    neo4j_uri: str = Field(default="bolt://localhost:7687")
    neo4j_user: str = Field(default="neo4j")
    neo4j_password: str = Field(default="soc_dev_password")


@lru_cache
def get_settings() -> Settings:
    """Cached — Settings is read from env once per process, not re-parsed on
    every dependency injection call.
    """
    return Settings()
