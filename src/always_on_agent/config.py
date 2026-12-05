"""Configuration: Pydantic Settings (env) + optional YAML file.

Priority: env vars > YAML file (config.yaml / AOA_CONFIG) > defaults.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


def _yaml_overrides() -> dict:
    path = os.environ.get("AOA_CONFIG") or "config.yaml"
    p = Path(path)
    if p.is_file():
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if isinstance(data, dict):
            return {str(k): v for k, v in data.items()}
    return {}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AOA_", env_file=".env", extra="ignore")

    app_name: str = "always-on-agent"
    # SQLite for dev/demo, PostgreSQL for production:
    #   AOA_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/aoa
    database_url: str = "sqlite:///./aoa.db"
    default_inbox: str = "default"
    permission_mode: Literal["allow_all", "deny_all", "manual"] = "allow_all"
    # LLM
    llm_provider: Literal["auto", "claude", "mock", "ollama", "openai"] = "auto"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    llm_max_tokens: int = 2048
    # OpenAI-compatible endpoint (Ollama / LM Studio / vLLM / OpenAI)
    openai_base_url: str = "http://localhost:11434/v1"
    openai_api_key: str = "ollama"
    openai_model: str = "gpt-oss:120b"
    llm_timeout_seconds: float = 600.0
    # Worker / scheduler
    worker_poll_seconds: float = 2.0
    scheduler_poll_seconds: float = 2.0
    worker_id: str = "worker-1"
    max_event_attempts: int = 3
    # Outbox
    outbox_webhook_url: str | None = None
    # Messaging control (Phase 2 hook): start quiet.
    min_outbox_interval_seconds: float = 0.0

    def __init__(self, **kwargs):
        merged = {**_yaml_overrides(), **kwargs}
        super().__init__(**merged)
        if self.anthropic_api_key is None:
            self.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY")


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(s: Settings | None = None) -> Settings:
    global _settings
    _settings = s or Settings()
    return _settings
