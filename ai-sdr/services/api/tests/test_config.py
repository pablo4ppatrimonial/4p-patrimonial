import pytest
from pydantic import ValidationError

from sdr_api.core.config import Settings

AUTH = "http://auth.local/auth/v1"


def test_url_do_supabase_passa_a_usar_asyncpg() -> None:
    s = Settings(
        database_url="postgresql://u:p@db:5432/postgres",
        redis_url="redis://r:6379/0",
        supabase_auth_url=AUTH,
    )
    assert s.database_url == "postgresql+asyncpg://u:p@db:5432/postgres"


def test_url_de_banco_que_nao_e_postgres_e_rejeitada() -> None:
    with pytest.raises(ValidationError):
        Settings(
            database_url="mysql://u:p@db/x", redis_url="redis://r:6379/0", supabase_auth_url=AUTH
        )


def test_variaveis_obrigatorias_ausentes_impedem_a_subida(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_origens_cors_separadas_por_virgula(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000, https://app.exemplo.com")
    s = Settings(
        database_url="postgresql://u:p@db/x", redis_url="redis://r:6379/0", supabase_auth_url=AUTH
    )
    assert s.cors_allowed_origins == ["http://localhost:3000", "https://app.exemplo.com"]


def _base(**kw: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u:p@db/x",
        redis_url="redis://r:6379/0",
        supabase_auth_url=AUTH,
        **kw,
    )


def test_chave_mestra_obrigatoria_em_producao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SECRETS_MASTER_KEYS", raising=False)
    with pytest.raises(ValidationError, match="SECRETS_MASTER_KEYS"):
        _base(app_env="production")
    assert _base(app_env="development").keyring() is None


def test_chave_mestra_mal_formada_impede_a_subida() -> None:
    with pytest.raises(ValidationError, match="32 bytes"):
        _base(secrets_master_keys="1:YWJj")


def test_chave_mestra_nao_aparece_no_repr() -> None:
    from sdr_api.core.crypto import generate_master_key

    key = generate_master_key()
    s = _base(secrets_master_keys=f"1:{key}")
    assert key not in repr(s)
    assert s.keyring() is not None and s.keyring().active_version == 1
