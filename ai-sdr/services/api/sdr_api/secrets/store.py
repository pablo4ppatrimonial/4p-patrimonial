"""Gravação e leitura de segredos de uma empresa.

Uso sempre dentro de uma transação com a empresa ativa (`member_transaction`
ou `tenant_transaction`): o RLS garante que só os segredos dela são vistos,
e a cifragem amarra cada envelope à empresa, ao id e ao tipo.

O valor em claro só existe na memória do processo que precisa dele (ex.: o
worker que abre a chamada). Nenhuma rota da API devolve o valor.
"""

import re
import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncConnection

from sdr_api.core.crypto import Keyring, SecretsUnavailableError

_KIND = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,63}$")
_SELECT = text("select kind, ciphertext, key_version from sdr.secrets where id = :id")
_SELECT_FOR_UPDATE = text(
    "select kind, ciphertext, key_version from sdr.secrets where id = :id for update"
)


class SecretNotFoundError(Exception):
    """Segredo inexistente nesta empresa."""


class SecretStore:
    def __init__(self, conn: AsyncConnection, keyring: Keyring | None, org_id: UUID) -> None:
        if keyring is None:
            raise SecretsUnavailableError("SECRETS_MASTER_KEYS não configurada")
        self._conn = conn
        self._keyring = keyring
        self._org_id = org_id

    async def create(self, kind: str, value: str) -> UUID:
        if not _KIND.match(kind):
            raise ValueError("tipo de segredo inválido")
        secret_id = uuid.uuid4()
        envelope = self._keyring.seal(value, org_id=self._org_id, secret_id=secret_id, kind=kind)
        await self._conn.execute(
            text(
                """insert into sdr.secrets (id, org_id, kind, ciphertext, key_version)
                   values (:id, :org, :kind, :ct, :v)"""
            ),
            {
                "id": secret_id,
                "org": self._org_id,
                "kind": kind,
                "ct": envelope,
                "v": self._keyring.active_version,
            },
        )
        return secret_id

    async def _row(self, secret_id: UUID, *, for_update: bool = False) -> Row[Any]:
        query = _SELECT_FOR_UPDATE if for_update else _SELECT
        row = (await self._conn.execute(query, {"id": secret_id})).one_or_none()
        if row is None:
            raise SecretNotFoundError(str(secret_id))
        return row

    async def reveal(self, secret_id: UUID) -> str:
        """Valor em claro. Se estiver numa chave mestra antiga, já recifra na ativa."""
        row = await self._row(secret_id)
        value = self._keyring.open(
            row.ciphertext,
            key_version=row.key_version,
            org_id=self._org_id,
            secret_id=secret_id,
            kind=row.kind,
        )
        if row.key_version != self._keyring.active_version:
            await self._rewrap(secret_id)
        return value

    async def replace(self, secret_id: UUID, value: str) -> None:
        row = await self._row(secret_id, for_update=True)
        envelope = self._keyring.seal(
            value, org_id=self._org_id, secret_id=secret_id, kind=row.kind
        )
        await self._conn.execute(
            text(
                """update sdr.secrets set ciphertext = :ct, key_version = :v, rotated_at = now()
                    where id = :id"""
            ),
            {"ct": envelope, "v": self._keyring.active_version, "id": secret_id},
        )

    async def delete(self, secret_id: UUID) -> None:
        result = await self._conn.execute(
            text("delete from sdr.secrets where id = :id returning id"), {"id": secret_id}
        )
        if result.first() is None:
            raise SecretNotFoundError(str(secret_id))

    async def _rewrap(self, secret_id: UUID) -> bool:
        row = await self._row(secret_id, for_update=True)
        if row.key_version == self._keyring.active_version:
            return False
        envelope = self._keyring.rewrap(
            row.ciphertext,
            key_version=row.key_version,
            org_id=self._org_id,
            secret_id=secret_id,
            kind=row.kind,
        )
        await self._conn.execute(
            text(
                """update sdr.secrets set ciphertext = :ct, key_version = :v, rotated_at = now()
                    where id = :id"""
            ),
            {"ct": envelope, "v": self._keyring.active_version, "id": secret_id},
        )
        return True

    async def rewrap_all(self) -> int:
        """Recifra todos os segredos da empresa que estão em chave mestra antiga."""
        ids = (
            await self._conn.execute(
                text("select id from sdr.secrets where key_version <> :v"),
                {"v": self._keyring.active_version},
            )
        ).scalars()
        count = 0
        for secret_id in list(ids):
            count += await self._rewrap(secret_id)
        return count
