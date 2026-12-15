"""Rotação da chave mestra: `python -m sdr_api.secrets.rotate`.

Passos (detalhes em docs/seguranca.md):
  1. acrescente a chave nova em SECRETS_MASTER_KEYS (ex.: "1:<antiga>,2:<nova>")
     e reinicie os serviços: a partir daí tudo é gravado com a versão 2;
  2. rode este comando: recifra os segredos que ainda estão em versões antigas,
     empresa por empresa (cada uma na própria transação, sob RLS);
  3. quando ele informar 0 pendentes, retire a chave antiga da variável.

Só a chave de dados de cada segredo é recifrada; o valor nunca sai do envelope
em claro neste processo e nada é registrado em log além de contagens.
"""

import asyncio
import json
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from sdr_api.core.config import get_settings
from sdr_api.core.db import tenant_transaction
from sdr_api.secrets.store import SecretStore


async def rotate() -> dict[str, int]:
    settings = get_settings()
    keyring = settings.keyring()
    if keyring is None:
        raise SystemExit("SECRETS_MASTER_KEYS não configurada")
    engine = create_async_engine(settings.database_url, pool_size=1)
    try:
        async with tenant_transaction(engine, org_id=None, user_id=None) as conn:
            orgs = list(
                (
                    await conn.execute(
                        text("select sdr.orgs_with_secrets_below(:v)"),
                        {"v": keyring.active_version},
                    )
                ).scalars()
            )
        rewrapped = 0
        for org_id in orgs:
            async with tenant_transaction(engine, org_id=org_id, user_id=None) as conn:
                rewrapped += await SecretStore(conn, keyring, org_id).rewrap_all()
        async with tenant_transaction(engine, org_id=None, user_id=None) as conn:
            pending = len(
                list(
                    (
                        await conn.execute(
                            text("select sdr.orgs_with_secrets_below(:v)"),
                            {"v": keyring.active_version},
                        )
                    ).scalars()
                )
            )
    finally:
        await engine.dispose()
    return {
        "active_version": keyring.active_version,
        "organizations": len(orgs),
        "rewrapped": rewrapped,
        "organizations_pending": pending,
    }


def main() -> None:
    result = asyncio.run(rotate())
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")
    if result["organizations_pending"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
