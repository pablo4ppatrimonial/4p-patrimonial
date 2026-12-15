"""Formatos de entrada e saída das rotas de empresas, membros e convites."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from sdr_api.orgs.permissions import InvitableRole, Role

Slug = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, pattern=r"^[a-z0-9]([a-z0-9-]{1,48}[a-z0-9])?$"
    ),
]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrganizationCreate(_In):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    slug: Slug


class OrganizationOut(BaseModel):
    id: UUID
    name: str
    slug: str
    status: str
    role: Role


class MeOut(BaseModel):
    id: UUID
    email: str | None
    full_name: str | None
    organizations: list[OrganizationOut]


class MemberOut(BaseModel):
    user_id: UUID
    email: str | None
    full_name: str | None
    role: Role
    created_at: datetime


class MemberRoleUpdate(_In):
    role: Role


class InvitationCreate(_In):
    email: EmailStr
    role: InvitableRole


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role: InvitableRole
    expires_at: datetime
    created_at: datetime
    expired: bool


class InvitationCreated(InvitationOut):
    # O link com o token só aparece aqui, uma vez. O banco guarda apenas o hash.
    accept_url: str


class InvitationAccept(_In):
    token: Annotated[str, Field(min_length=32, max_length=256)]


class InvitationAccepted(BaseModel):
    org_id: UUID
    role: Role
