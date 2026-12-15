"""Segredos cifrados no Postgres real, com o papel restrito `sdr_api`.

Prova o critério da etapa 1.5: o valor não é legível no banco (nem por quem
tem acesso total, como o papel postgres), só a API com a chave mestra o lê, um
envelope copiado para outra empresa não abre, e a rotação troca a chave mestra
sem perder nada.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from sdr_api.core.crypto import DecryptionError, Keyring, generate_master_key
from sdr_api.core.db import tenant_transaction
from sdr_api.secrets.store import SecretNotFoundError, SecretStore

pytestmark = pytest.mark.integration

VALUE = "twilio-auth-token-7f3a9c1e5b"


async def _org(api: AsyncEngine, user: uuid.UUID) -> uuid.UUID:
    async with tenant_transaction(api, org_id=None, user_id=user) as conn:
        return (
            await conn.execute(
                text("select sdr.create_organization(:n, :s)"),
                {"n": "Empresa Segredos", "s": f"seg-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()


async def test_segredo_ilegivel_no_banco_e_legivel_pela_api(engines, two_users) -> None:
    api, admin = engines
    user_a, user_b = two_users
    org_a, org_b = await _org(api, user_a), await _org(api, user_b)
    keyring = Keyring.from_config(f"1:{generate_master_key()}")

    async with tenant_transaction(api, org_id=org_a, user_id=user_a) as conn:
        secret_id = await SecretStore(conn, keyring, org_a).create("twilio_auth_token", VALUE)

    # Nem o papel postgres (acesso total) encontra o valor em lugar nenhum da linha.
    async with admin.begin() as conn:
        row = (
            await conn.execute(
                text(
                    "select ciphertext, key_version, to_jsonb(s)::text as dump "
                    "from sdr.secrets s where id = :id"
                ),
                {"id": secret_id},
            )
        ).one()
        audit = (
            await conn.execute(
                text(
                    "select string_agg(diff::text, ' ') from sdr.audit_logs where entity_id = :id"
                ),
                {"id": str(secret_id)},
            )
        ).scalar_one()
    assert VALUE.encode() not in bytes(row.ciphertext)
    assert VALUE not in row.dump
    assert row.key_version == 1
    assert audit and VALUE not in audit and "ciphertext" not in audit

    async with tenant_transaction(api, org_id=org_a, user_id=user_a) as conn:
        assert await SecretStore(conn, keyring, org_a).reveal(secret_id) == VALUE

    # Outra empresa: o RLS esconde a linha.
    async with tenant_transaction(api, org_id=org_b, user_id=user_b) as conn:
        with pytest.raises(SecretNotFoundError):
            await SecretStore(conn, keyring, org_b).reveal(secret_id)

    # Mesmo copiando o envelope para a empresa B (acesso direto ao banco), não abre.
    async with admin.begin() as conn:
        copy_id = (
            await conn.execute(
                text(
                    "insert into sdr.secrets (org_id, kind, ciphertext, key_version) "
                    "select :org, kind, ciphertext, key_version from sdr.secrets "
                    "where id = :id returning id"
                ),
                {"org": org_b, "id": secret_id},
            )
        ).scalar_one()
    async with tenant_transaction(api, org_id=org_b, user_id=user_b) as conn:
        with pytest.raises(DecryptionError):
            await SecretStore(conn, keyring, org_b).reveal(copy_id)

    # Chave mestra errada: não abre.
    other = Keyring.from_config(f"1:{generate_master_key()}")
    async with tenant_transaction(api, org_id=org_a, user_id=user_a) as conn:
        with pytest.raises(DecryptionError):
            await SecretStore(conn, other, org_a).reveal(secret_id)


async def test_rotacao_da_chave_mestra(engines, two_users) -> None:
    api, admin = engines
    user_a, _ = two_users
    org = await _org(api, user_a)
    k1, k2 = generate_master_key(), generate_master_key()
    old = Keyring.from_config(f"1:{k1}")

    async with tenant_transaction(api, org_id=org, user_id=user_a) as conn:
        store = SecretStore(conn, old, org)
        first = await store.create("hubspot_token", "valor-1")
        second = await store.create("meta_app_secret", "valor-2")

    both = Keyring.from_config(f"1:{k1},2:{k2}")
    async with tenant_transaction(api, org_id=None, user_id=None) as conn:
        pending = (
            (await conn.execute(text("select sdr.orgs_with_secrets_below(2)"))).scalars().all()
        )
    assert org in pending

    # Leitura com a chave nova ativa já recifra aquele segredo.
    async with tenant_transaction(api, org_id=org, user_id=None) as conn:
        assert await SecretStore(conn, both, org).reveal(first) == "valor-1"
    # O resto vai pela rotação em lote (processo do sistema, sem usuário).
    async with tenant_transaction(api, org_id=org, user_id=None) as conn:
        assert await SecretStore(conn, both, org).rewrap_all() == 1

    async with admin.begin() as conn:
        versions = (
            (
                await conn.execute(
                    text("select key_version from sdr.secrets where org_id = :org"), {"org": org}
                )
            )
            .scalars()
            .all()
        )
        actors = (
            (
                await conn.execute(
                    text(
                        "select actor_type from sdr.audit_logs "
                        "where org_id = :org and action = 'secrets.update'"
                    ),
                    {"org": org},
                )
            )
            .scalars()
            .all()
        )
    assert versions == [2, 2]
    assert actors == ["system", "system"]

    # Sem a chave antiga, tudo continua legível.
    only_new = Keyring.from_config(f"2:{k2}")
    async with tenant_transaction(api, org_id=org, user_id=user_a) as conn:
        store = SecretStore(conn, only_new, org)
        assert await store.reveal(first) == "valor-1"
        assert await store.reveal(second) == "valor-2"
        await store.replace(second, "valor-2-novo")
        assert await store.reveal(second) == "valor-2-novo"
        await store.delete(first)
        with pytest.raises(SecretNotFoundError):
            await store.reveal(first)
