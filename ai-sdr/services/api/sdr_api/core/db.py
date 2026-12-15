"""Acesso ao banco com contexto de empresa (multiempresa via RLS).

Requisições de usuários usam `member_transaction`, que só ativa a empresa se o
usuário for membro dela (conferido no banco por `sdr.enter_org`). Processos do
sistema (workers) usam `tenant_transaction`. As duas abrem uma transação e
definem, só para ela (`set_config(..., true)`), a empresa ativa e o usuário.
As políticas RLS do Postgres usam esses valores para liberar apenas as linhas
da empresa ativa. Como o valor é local à transação,
uma conexão devolvida ao pool não carrega o contexto para a próxima requisição.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from sdr_api.core.logging import client_ip_var, request_id_var

# app.request_id e app.client_ip são lidos pelo gatilho de auditoria
# (sdr.audit_row_change): em qual requisição e de qual IP a mudança aconteceu.
# Tudo num único comando: uma ida ao banco por transação.
_SET_CONTEXT = text(
    "select set_config('app.org_id', :org_id, true), set_config('app.user_id', :user_id, true),"
    " set_config('app.request_id', :request_id, true),"
    " set_config('app.client_ip', :client_ip, true)"
)


def _request_context() -> dict[str, str]:
    return {"request_id": request_id_var.get() or "", "client_ip": client_ip_var.get() or ""}


@asynccontextmanager
async def tenant_transaction(
    engine: AsyncEngine, *, org_id: UUID | None, user_id: UUID | None
) -> AsyncIterator[AsyncConnection]:
    """Transação com empresa e usuário definidos.

    `org_id=None`: nenhuma empresa ativa (só operações sem empresa, como listar
    as empresas do usuário ou criar uma nova).
    `user_id=None`: processo do sistema (workers), sem usuário.

    Não confere se o usuário pertence à empresa: para requisições de usuários
    use `member_transaction`.
    """
    async with engine.begin() as conn:
        await conn.execute(
            _SET_CONTEXT,
            {
                "org_id": str(org_id) if org_id else "",
                "user_id": str(user_id) if user_id else "",
                **_request_context(),
            },
        )
        yield conn


_SET_USER = text(
    "select set_config('app.user_id', :user_id, true),"
    " set_config('app.request_id', :request_id, true),"
    " set_config('app.client_ip', :client_ip, true)"
)
_ENTER_ORG = text("select sdr.enter_org(:org_id)")


class NotAMemberError(Exception):
    """O usuário não pertence à empresa (ou ela não existe)."""


@dataclass(frozen=True)
class MemberContext:
    conn: AsyncConnection
    user_id: UUID
    org_id: UUID
    role: str


@asynccontextmanager
async def member_transaction(
    engine: AsyncEngine, *, user_id: UUID, org_id: UUID
) -> AsyncIterator[MemberContext]:
    """Transação de um usuário dentro de uma empresa da qual ele é membro.

    `sdr.enter_org` confere a associação e só então define `app.org_id`, tudo
    na mesma transação. Levanta `NotAMemberError` se o usuário não for membro.
    """
    async with engine.begin() as conn:
        await conn.execute(_SET_USER, {"user_id": str(user_id), **_request_context()})
        try:
            role = (await conn.execute(_ENTER_ORG, {"org_id": str(org_id)})).scalar_one()
        except DBAPIError as exc:
            if sqlstate(exc) == "42501":
                raise NotAMemberError from exc
            raise
        yield MemberContext(conn=conn, user_id=user_id, org_id=org_id, role=role)


def sqlstate(exc: DBAPIError) -> str | None:
    """Código SQLSTATE do erro do Postgres (ex.: '23505' = valor duplicado)."""
    orig = exc.orig
    for candidate in (orig, getattr(orig, "__cause__", None)):
        code = getattr(candidate, "sqlstate", None) or getattr(candidate, "pgcode", None)
        if isinstance(code, str):
            return code
    return None
