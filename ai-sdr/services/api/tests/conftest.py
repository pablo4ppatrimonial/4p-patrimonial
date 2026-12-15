import os

import pytest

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
