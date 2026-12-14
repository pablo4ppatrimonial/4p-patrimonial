"""Conexões compartilhadas (Postgres e Redis), abertas no startup e fechadas no shutdown."""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from sdr_api.core.config import Settings


@dataclass
class Resources:
    engine: AsyncEngine
    redis: Redis

    @classmethod
    def from_settings(cls, settings: Settings) -> "Resources":
        engine = create_async_engine(settings.database_url, pool_pre_ping=True, pool_size=5)
        redis = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=settings.health_check_timeout_seconds,
            socket_timeout=settings.health_check_timeout_seconds,
        )
        return cls(engine=engine, redis=redis)

    async def close(self) -> None:
        await self.redis.aclose()
        await self.engine.dispose()
