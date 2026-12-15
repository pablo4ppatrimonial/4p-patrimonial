import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from sdr_api.core.config import Settings


@pytest.fixture
def unreachable_settings() -> Settings:
    """Configuração apontando para portas sem nenhum serviço (testa o caminho de erro)."""
    return Settings(
        app_env="test",
        database_url="postgresql://user:pass@127.0.0.1:1/none",
        redis_url="redis://127.0.0.1:1/0",
        supabase_auth_url="http://127.0.0.1:1/auth/v1",
        health_check_timeout_seconds=0.5,
    )


@pytest.fixture
def live_settings() -> Settings:
    """Configuração com Postgres e Redis reais; o teste é pulado se não houver."""
    database_url = os.environ.get("DATABASE_URL")
    redis_url = os.environ.get("REDIS_URL")
    auth_url = os.environ.get("SUPABASE_AUTH_URL")
    if not (database_url and redis_url and auth_url):
        pytest.skip("DATABASE_URL, REDIS_URL e SUPABASE_AUTH_URL não definidos")
    return Settings(
        app_env="test",
        database_url=database_url,
        redis_url=redis_url,
        supabase_auth_url=auth_url,
        supabase_jwks_url=os.environ.get("SUPABASE_JWKS_URL") or None,
    )


def _asyncpg(url: str) -> str:
    return Settings(
        database_url=url, redis_url="redis://unused", supabase_auth_url="http://unused"
    ).database_url


@pytest.fixture
async def engines() -> AsyncIterator[tuple[AsyncEngine, AsyncEngine]]:
    api_url = os.environ.get("DATABASE_URL")
    admin_url = os.environ.get("DATABASE_ADMIN_URL")
    if not (api_url and admin_url):
        pytest.skip("DATABASE_URL e DATABASE_ADMIN_URL não definidos")
    # pool_size=1: força a reutilização da MESMA conexão entre transações.
    api = create_async_engine(_asyncpg(api_url), pool_size=1, max_overflow=0)
    admin = create_async_engine(_asyncpg(admin_url))
    yield api, admin
    await api.dispose()
    await admin.dispose()


@pytest.fixture
async def two_users(
    engines: tuple[AsyncEngine, AsyncEngine],
) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    _, admin = engines
    user_a, user_b = uuid.uuid4(), uuid.uuid4()
    async with admin.begin() as conn:
        for user in (user_a, user_b):
            await conn.execute(
                text("insert into auth.users (id, email) values (:id, :email)"),
                {"id": user, "email": f"teste-{user}@teste.local"},
            )
    yield user_a, user_b
    async with admin.begin() as conn:
        await conn.execute(
            text(
                "delete from sdr.organizations where id in "
                "(select org_id from sdr.memberships where user_id = any(:ids))"
            ),
            {"ids": [user_a, user_b]},
        )
        await conn.execute(
            text("delete from auth.users where id = any(:ids)"), {"ids": [user_a, user_b]}
        )
