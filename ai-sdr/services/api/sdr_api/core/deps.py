"""Dependências das rotas: usuário autenticado e transação na empresa."""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncConnection

from sdr_api.core.auth import AuthUnavailableError, AuthUser, InvalidTokenError
from sdr_api.core.db import MemberContext, NotAMemberError, member_transaction, tenant_transaction
from sdr_api.core.resources import Resources

_bearer = HTTPBearer(auto_error=False)


def get_resources(request: Request) -> Resources:
    return request.app.state.resources


async def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthUser:
    if credentials is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Faça login para continuar",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return await get_resources(request).verifier.verify(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Sessão inválida ou expirada",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except AuthUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Serviço de login indisponível"
        ) from exc


CurrentUser = Annotated[AuthUser, Depends(current_user)]


async def user_connection(request: Request, user: CurrentUser) -> AsyncIterator[AsyncConnection]:
    """Transação do usuário sem empresa ativa (listar empresas, criar empresa)."""
    engine = get_resources(request).engine
    async with tenant_transaction(engine, org_id=None, user_id=user.id) as conn:
        yield conn


async def org_member(
    org_id: UUID, request: Request, user: CurrentUser
) -> AsyncIterator[MemberContext]:
    """Transação dentro da empresa `org_id` da rota; 404 se o usuário não for membro."""
    engine = get_resources(request).engine
    try:
        async with member_transaction(engine, user_id=user.id, org_id=org_id) as ctx:
            yield ctx
    except NotAMemberError as exc:
        # 404 em vez de 403: não revela se a empresa existe.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Empresa não encontrada") from exc


# scope="function": a transação termina (commit ou rollback) ANTES de a resposta
# sair. Se o commit falhar, o cliente recebe o erro, não um falso sucesso.
UserConnection = Annotated[AsyncConnection, Depends(user_connection, scope="function")]
OrgMember = Annotated[MemberContext, Depends(org_member, scope="function")]
