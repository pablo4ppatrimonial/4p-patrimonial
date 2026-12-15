"""Isolamento entre empresas visto pela API, com o papel restrito `sdr_api`.

Exige o Supabase local com as migrations aplicadas (`make db-up`) e:
  DATABASE_URL       -> papel sdr_api (o mesmo que a API usa)
  DATABASE_ADMIN_URL -> papel postgres, só para criar/remover usuários de teste
"""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from sdr_api.core.config import Settings
from sdr_api.core.db import tenant_transaction

pytestmark = pytest.mark.integration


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


async def _create_org_with_lead(
    api: AsyncEngine, user: uuid.UUID, slug: str, phone: str
) -> tuple[uuid.UUID, uuid.UUID]:
    async with tenant_transaction(api, org_id=None, user_id=user) as conn:
        org = (
            await conn.execute(
                text("select sdr.create_organization(:name, :slug)"),
                {"name": f"Empresa {slug}", "slug": slug},
            )
        ).scalar_one()
    async with tenant_transaction(api, org_id=org, user_id=user) as conn:
        lead = (
            await conn.execute(
                text(
                    "insert into sdr.leads (org_id, phone_e164, source) "
                    "values (:org, :phone, 'manual') returning id"
                ),
                {"org": org, "phone": phone},
            )
        ).scalar_one()
    return org, lead


async def test_cada_empresa_ve_somente_os_proprios_leads(engines, two_users) -> None:
    api, _ = engines
    user_a, user_b = two_users
    suffix = uuid.uuid4().hex[:8]
    org_a, lead_a = await _create_org_with_lead(api, user_a, f"a-{suffix}", "+5511987654321")
    org_b, lead_b = await _create_org_with_lead(api, user_b, f"b-{suffix}", "+5511912345678")

    async with tenant_transaction(api, org_id=org_a, user_id=user_a) as conn:
        visible = (await conn.execute(text("select id from sdr.leads"))).scalars().all()
        assert visible == [lead_a]
        updated = await conn.execute(
            text("update sdr.leads set full_name = 'invadido' where id = :id"), {"id": lead_b}
        )
        assert updated.rowcount == 0

    async with tenant_transaction(api, org_id=org_b, user_id=user_b) as conn:
        visible = (await conn.execute(text("select id from sdr.leads"))).scalars().all()
        assert visible == [lead_b]


async def test_gravar_em_nome_de_outra_empresa_e_recusado(engines, two_users) -> None:
    api, _ = engines
    user_a, user_b = two_users
    suffix = uuid.uuid4().hex[:8]
    org_a, _ = await _create_org_with_lead(api, user_a, f"a-{suffix}", "+5511987654321")
    org_b, _ = await _create_org_with_lead(api, user_b, f"b-{suffix}", "+5511912345678")

    with pytest.raises(DBAPIError, match="row-level security"):
        async with tenant_transaction(api, org_id=org_a, user_id=user_a) as conn:
            await conn.execute(
                text(
                    "insert into sdr.leads (org_id, phone_e164, source) "
                    "values (:org, '+5511955554444', 'manual')"
                ),
                {"org": org_b},
            )


async def test_contexto_nao_vaza_para_a_proxima_transacao_na_mesma_conexao(
    engines, two_users
) -> None:
    api, _ = engines
    user_a, _ = two_users
    org_a, _ = await _create_org_with_lead(
        api, user_a, f"a-{uuid.uuid4().hex[:8]}", "+5511987654321"
    )

    async with tenant_transaction(api, org_id=org_a, user_id=user_a) as conn:
        pid_first = (await conn.execute(text("select pg_backend_pid()"))).scalar_one()
        assert (await conn.execute(text("select count(*) from sdr.leads"))).scalar_one() == 1

    # Mesma conexão física (pool_size=1), transação nova sem empresa: nada visível.
    async with api.begin() as conn:
        assert (await conn.execute(text("select pg_backend_pid()"))).scalar_one() == pid_first
        assert (await conn.execute(text("select count(*) from sdr.leads"))).scalar_one() == 0
        org_setting = (
            await conn.execute(text("select current_setting('app.org_id', true)"))
        ).scalar_one()
        assert org_setting in (None, "")


async def test_papel_da_api_nao_ignora_rls(engines) -> None:
    api, _ = engines
    async with api.connect() as conn:
        row = (
            await conn.execute(
                text("select rolbypassrls, rolsuper from pg_roles where rolname = current_user")
            )
        ).one()
    assert row == (False, False)
