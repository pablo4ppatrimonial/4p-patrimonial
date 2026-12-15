"""Rotas de conta, empresas, membros e convites (Etapa 1.3)."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from sdr_api.core.db import sqlstate
from sdr_api.core.deps import CurrentUser, OrgMember, UserConnection
from sdr_api.orgs import permissions
from sdr_api.orgs.schemas import (
    InvitationAccept,
    InvitationAccepted,
    InvitationCreate,
    InvitationCreated,
    InvitationOut,
    MemberOut,
    MemberRoleUpdate,
    MeOut,
    OrganizationCreate,
    OrganizationOut,
)

router = APIRouter()


def _forbidden(exc: permissions.PermissionDenied) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))


# -----------------------------------------------------------------------------
# Conta
# -----------------------------------------------------------------------------
@router.get("/me", response_model=MeOut, tags=["conta"])
async def me(user: CurrentUser, conn: UserConnection) -> MeOut:
    profile = (
        await conn.execute(
            text("select full_name, email from sdr.profiles where id = :id"), {"id": user.id}
        )
    ).one_or_none()
    rows = (
        await conn.execute(
            text(
                """
                select o.id, o.name, o.slug::text as slug, o.status, m.role
                  from sdr.memberships m
                  join sdr.organizations o on o.id = m.org_id
                 where m.user_id = :uid
                 order by o.name
                """
            ),
            {"uid": user.id},
        )
    ).mappings()
    return MeOut(
        id=user.id,
        email=(profile.email if profile else None) or user.email,
        full_name=profile.full_name if profile else None,
        organizations=[OrganizationOut(**row) for row in rows],
    )


# -----------------------------------------------------------------------------
# Empresas
# -----------------------------------------------------------------------------
@router.post(
    "/orgs", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED, tags=["empresas"]
)
async def create_organization(body: OrganizationCreate, conn: UserConnection) -> OrganizationOut:
    try:
        async with conn.begin_nested():
            org_id = (
                await conn.execute(
                    text("select sdr.create_organization(:name, :slug)"),
                    {"name": body.name, "slug": body.slug},
                )
            ).scalar_one()
    except DBAPIError as exc:
        if sqlstate(exc) == "23505":
            raise HTTPException(status.HTTP_409_CONFLICT, "Este endereço já está em uso") from exc
        if sqlstate(exc) == "23514":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Nome ou endereço inválido"
            ) from exc
        raise
    return OrganizationOut(id=org_id, name=body.name, slug=body.slug, status="active", role="owner")


@router.get("/orgs/{org_id}", response_model=OrganizationOut, tags=["empresas"])
async def get_organization(member: OrgMember) -> OrganizationOut:
    row = (
        (
            await member.conn.execute(
                text(
                    """select id, name, slug::text as slug, status
                         from sdr.organizations where id = :id"""
                ),
                {"id": member.org_id},
            )
        )
        .mappings()
        .one()
    )
    return OrganizationOut(**row, role=member.role)


# -----------------------------------------------------------------------------
# Membros
# -----------------------------------------------------------------------------
_MEMBER_SELECT = """
    select m.user_id, p.email::text as email, p.full_name, m.role, m.created_at
      from sdr.memberships m
      join sdr.profiles p on p.id = m.user_id
     where m.org_id = sdr.current_org_id()
"""
# Atenção: o RLS de memberships também mostra as associações do próprio usuário
# em outras empresas. Toda consulta de membros filtra pela empresa ativa.


@router.get("/orgs/{org_id}/members", response_model=list[MemberOut], tags=["membros"])
async def list_members(member: OrgMember) -> list[MemberOut]:
    rows = (await member.conn.execute(text(_MEMBER_SELECT + " order by m.created_at"))).mappings()
    return [MemberOut(**row) for row in rows]


async def _target_role(conn: AsyncConnection, user_id: UUID) -> str:
    role = (
        await conn.execute(
            text(
                """select role from sdr.memberships
                    where org_id = sdr.current_org_id() and user_id = :uid
                      for update"""
            ),
            {"uid": user_id},
        )
    ).scalar_one_or_none()
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membro não encontrado")
    return role


def _raise_if_last_owner(exc: DBAPIError) -> None:
    if sqlstate(exc) == "23514":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A empresa precisa de pelo menos um owner"
        ) from exc


@router.patch("/orgs/{org_id}/members/{user_id}", response_model=MemberOut, tags=["membros"])
async def change_member_role(user_id: UUID, body: MemberRoleUpdate, member: OrgMember) -> MemberOut:
    target_role = await _target_role(member.conn, user_id)
    try:
        permissions.check_role_change(member.role, target_role, body.role)
    except permissions.PermissionDenied as exc:
        raise _forbidden(exc) from exc
    try:
        async with member.conn.begin_nested():
            await member.conn.execute(
                text(
                    """update sdr.memberships set role = :role
                        where org_id = sdr.current_org_id() and user_id = :uid"""
                ),
                {"role": body.role, "uid": user_id},
            )
    except DBAPIError as exc:
        _raise_if_last_owner(exc)
        raise
    row = (
        (
            await member.conn.execute(
                text(_MEMBER_SELECT + " and m.user_id = :uid"), {"uid": user_id}
            )
        )
        .mappings()
        .one()
    )
    return MemberOut(**row)


@router.delete(
    "/orgs/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["membros"]
)
async def remove_member(user_id: UUID, member: OrgMember) -> Response:
    target_role = await _target_role(member.conn, user_id)
    try:
        permissions.check_removal(
            actor_role=member.role, is_self=user_id == member.user_id, target_role=target_role
        )
    except permissions.PermissionDenied as exc:
        raise _forbidden(exc) from exc
    try:
        async with member.conn.begin_nested():
            await member.conn.execute(
                text(
                    """delete from sdr.memberships
                        where org_id = sdr.current_org_id() and user_id = :uid"""
                ),
                {"uid": user_id},
            )
    except DBAPIError as exc:
        _raise_if_last_owner(exc)
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# -----------------------------------------------------------------------------
# Convites
# -----------------------------------------------------------------------------


def _hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


@router.post(
    "/orgs/{org_id}/invitations",
    response_model=InvitationCreated,
    status_code=status.HTTP_201_CREATED,
    tags=["convites"],
)
async def create_invitation(
    body: InvitationCreate, member: OrgMember, request: Request
) -> InvitationCreated:
    try:
        permissions.check_invite(member.role, body.role)
    except permissions.PermissionDenied as exc:
        raise _forbidden(exc) from exc

    already_member = (
        await member.conn.execute(
            text(
                """select 1 from sdr.memberships m join sdr.profiles p on p.id = m.user_id
                    where m.org_id = sdr.current_org_id() and p.email = :email"""
            ),
            {"email": body.email},
        )
    ).first()
    if already_member:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta pessoa já é membro da empresa")

    settings = request.app.state.settings
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(hours=settings.invite_ttl_hours)
    try:
        async with member.conn.begin_nested():
            # Convite pendente vencido não deve bloquear um novo para o mesmo e-mail.
            await member.conn.execute(
                text(
                    """update sdr.invitations set revoked_at = now()
                        where email = :email and accepted_at is null and revoked_at is null
                          and expires_at <= now()"""
                ),
                {"email": body.email},
            )
            row = (
                (
                    await member.conn.execute(
                        text(
                            """insert into sdr.invitations
                                 (org_id, email, role, token_hash, invited_by, expires_at)
                               values (:org, :email, :role, :hash, :by, :exp)
                               returning id, email::text as email, role, expires_at,
                                         created_at, expires_at <= now() as expired"""
                        ),
                        {
                            "org": member.org_id,
                            "email": body.email,
                            "role": body.role,
                            "hash": _hash_token(token),
                            "by": member.user_id,
                            "exp": expires_at,
                        },
                    )
                )
                .mappings()
                .one()
            )
    except DBAPIError as exc:
        if sqlstate(exc) == "23505":
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Já existe um convite pendente para este e-mail"
            ) from exc
        raise
    # Token no fragmento (#): o navegador não o envia ao servidor nem em Referer.
    accept_url = f"{settings.app_public_url}/convites/aceitar#token={token}"
    return InvitationCreated(**row, accept_url=accept_url)


@router.get("/orgs/{org_id}/invitations", response_model=list[InvitationOut], tags=["convites"])
async def list_invitations(member: OrgMember) -> list[InvitationOut]:
    try:
        permissions.require_member_manager(member.role)
    except permissions.PermissionDenied as exc:
        raise _forbidden(exc) from exc
    rows = (
        await member.conn.execute(
            text(
                """select id, email::text as email, role, expires_at, created_at,
                          expires_at <= now() as expired
                     from sdr.invitations
                    where accepted_at is null and revoked_at is null
                     order by created_at desc"""
            )
        )
    ).mappings()
    return [InvitationOut(**row) for row in rows]


@router.delete(
    "/orgs/{org_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["convites"],
)
async def revoke_invitation(invitation_id: UUID, member: OrgMember) -> Response:
    try:
        permissions.require_member_manager(member.role)
    except permissions.PermissionDenied as exc:
        raise _forbidden(exc) from exc
    revoked = (
        await member.conn.execute(
            text(
                """update sdr.invitations set revoked_at = now()
                    where id = :id and accepted_at is null and revoked_at is null
                    returning id"""
            ),
            {"id": invitation_id},
        )
    ).first()
    if revoked is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Convite pendente não encontrado")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invitations/accept", response_model=InvitationAccepted, tags=["convites"])
async def accept_invitation(
    body: InvitationAccept, user: CurrentUser, conn: UserConnection
) -> InvitationAccepted:
    try:
        async with conn.begin_nested():
            org_id = (
                await conn.execute(text("select sdr.accept_invitation(:t)"), {"t": body.token})
            ).scalar_one()
    except DBAPIError as exc:
        code = sqlstate(exc)
        if code == "P0002":
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Convite inválido, expirado ou já usado"
            ) from exc
        if code == "42501":
            raise HTTPException(status.HTTP_403_FORBIDDEN, _db_message(exc)) from exc
        raise
    role = (
        await conn.execute(
            text("select role from sdr.memberships where org_id = :org and user_id = :uid"),
            {"org": org_id, "uid": user.id},
        )
    ).scalar_one()
    return InvitationAccepted(org_id=org_id, role=role)


def _db_message(exc: DBAPIError) -> str:
    """Mensagem do RAISE EXCEPTION da função do banco (texto escrito por nós)."""
    orig = exc.orig
    for candidate in (getattr(orig, "__cause__", None), orig):
        message = getattr(candidate, "message", None)
        if isinstance(message, str) and message:
            return message
    return "Sem permissão"
