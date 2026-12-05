"""Centralized environment-driven configuration for ORBIT."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    orbit_env: str = Field(default="development")
    orbit_data_dir: Path = Field(default=Path("./data"))
    orbit_packages_dir: Path = Field(default=Path("./data/harbor_packages"))
    orbit_repos_dir: Path = Field(default=Path("./data/repos"))
    orbit_harbor_bin: str = Field(default="harbor")

    # Persistence
    database_url: str = Field(default="sqlite:///./data/orbit.db")
    redis_url: str = Field(default="redis://localhost:6379/0")

    # Security
    orbit_encryption_key: str = Field(default="")
    orbit_api_auth_token: str = Field(default="")
    orbit_docker_network: str = Field(default="none")
    orbit_docker_memory_limit: str = Field(default="2g")
    orbit_docker_cpu_limit: str = Field(default="2")
    orbit_exec_timeout_sec: int = Field(default=180)

    # Provider credentials (never logged or returned in plaintext)
    openai_api_key: str = Field(default="")
    anthropic_api_key: str = Field(default="")
    gemini_api_key: str = Field(default="")
    openrouter_api_key: str = Field(default="")
    groq_api_key: str = Field(default="")
    ollama_base_url: str = Field(default="http://localhost:11434")

    # Prune AI Gateway (optional — routes all LLM calls through Prune for caching + key protection)
    prune_api_key: str = Field(default="")
    prune_base_url: str = Field(default="https://api.withprune.com/v1")

    # Prototype mode — use free OpenRouter models with branded display names; zero cost
    prototype_mode: bool = Field(default=False)

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    def ensure_dirs(self) -> None:
        self.orbit_data_dir.mkdir(parents=True, exist_ok=True)
        self.orbit_packages_dir.mkdir(parents=True, exist_ok=True)
        self.orbit_repos_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
