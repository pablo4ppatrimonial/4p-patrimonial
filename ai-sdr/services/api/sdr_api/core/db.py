"""Acesso ao banco com contexto de empresa (multiempresa via RLS).

Toda operação de negócio deve passar por `tenant_transaction`. Ela abre uma
transação e define, só para ela (`set_config(..., true)`), a empresa ativa e o
usuário autenticado. As políticas RLS do Postgres usam esses valores para
liberar apenas as linhas da empresa ativa. Como o valor é local à transação,
uma conexão devolvida ao pool não carrega o contexto para a próxima requisição.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

_SET_CONTEXT = text(
    "select set_config('app.org_id', :org_id, true), set_config('app.user_id', :user_id, true)"
)


@asynccontextmanager
async def tenant_transaction(
    engine: AsyncEngine, *, org_id: UUID | None, user_id: UUID | None
) -> AsyncIterator[AsyncConnection]:
    """Transação com empresa e usuário definidos.

    `org_id=None`: nenhuma empresa ativa (só operações sem empresa, como listar
    as empresas do usuário ou criar uma nova).
    `user_id=None`: processo do sistema (workers), sem usuário.

    A verificação de que o usuário pertence à empresa é feita pela camada de
    autenticação (Etapa 1.3) antes de chamar esta função.
    """
    async with engine.begin() as conn:
        await conn.execute(
            _SET_CONTEXT,
            {"org_id": str(org_id) if org_id else "", "user_id": str(user_id) if user_id else ""},
        )
        yield conn
