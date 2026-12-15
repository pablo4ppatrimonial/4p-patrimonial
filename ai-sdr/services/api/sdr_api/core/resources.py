"""Conexões compartilhadas (Postgres, Redis e HTTP), abertas no startup e fechadas no shutdown."""

from dataclasses import dataclass

import httpx
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from sdr_api.core.auth import TokenVerifier
from sdr_api.core.config import Settings
from sdr_api.core.crypto import Keyring


@dataclass
class Resources:
    engine: AsyncEngine
    redis: Redis
    http: httpx.AsyncClient
    verifier: TokenVerifier
    # None quando SECRETS_MASTER_KEYS não está definida (só em dev/test).
    keyring: Keyring | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> "Resources":
        engine = create_async_engine(settings.database_url, pool_pre_ping=True, pool_size=5)
        redis = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=settings.health_check_timeout_seconds,
            socket_timeout=settings.health_check_timeout_seconds,
        )
        http = httpx.AsyncClient(timeout=httpx.Timeout(5.0))
        verifier = TokenVerifier(
            jwks_url=settings.jwks_url,
            issuer=settings.supabase_auth_url,
            http=http,
            cache_seconds=settings.jwks_cache_seconds,
        )
        return cls(
            engine=engine, redis=redis, http=http, verifier=verifier, keyring=settings.keyring()
        )

    async def close(self) -> None:
        await self.http.aclose()
        await self.redis.aclose()
        await self.engine.dispose()
