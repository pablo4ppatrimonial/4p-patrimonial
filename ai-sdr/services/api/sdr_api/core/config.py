"""Configuração da API lida de variáveis de ambiente (ver docs/env.md)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Obrigatórias: a API não sobe sem elas (falha rápida em vez de erro escondido).
    database_url: str = Field(min_length=1)
    redis_url: str = Field(min_length=1)

    # Lista separada por vírgulas: "http://localhost:3000,https://app.exemplo.com"
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    health_check_timeout_seconds: float = 2.0

    # Supabase Auth. O emissor dos tokens é a URL do Auth do projeto, por
    # exemplo https://<ref>.supabase.co/auth/v1 (local: http://127.0.0.1:54321/auth/v1).
    supabase_auth_url: str = Field(min_length=1)
    # Onde buscar as chaves públicas que assinam os tokens. Padrão:
    # <supabase_auth_url>/.well-known/jwks.json
    supabase_jwks_url: str | None = None
    jwks_cache_seconds: int = Field(default=600, ge=30)

    # Endereço do painel web, usado para montar o link do convite.
    app_public_url: str = "http://localhost:3000"
    invite_ttl_hours: int = Field(default=168, ge=1, le=720)

    @property
    def jwks_url(self) -> str:
        return self.supabase_jwks_url or f"{self.supabase_auth_url}/.well-known/jwks.json"

    @field_validator("supabase_auth_url", "app_public_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg_driver(cls, value: str) -> str:
        """Aceita a URL no formato do Supabase (postgresql://) e usa o driver asyncpg."""
        for prefix in ("postgresql://", "postgres://"):
            if value.startswith(prefix):
                return "postgresql+asyncpg://" + value[len(prefix) :]
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL deve começar com postgresql://")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
