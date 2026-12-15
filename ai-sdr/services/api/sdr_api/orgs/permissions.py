"""Quem pode fazer o quê dentro de uma empresa.

Papéis, do maior para o menor poder:
  owner   — tudo, inclusive promover outros a owner.
  admin   — gerencia membros e convites, mas não mexe em owners.
  manager — gerencia a operação (campanhas, leads); não gerencia membros.
  seller  — trabalha os leads que recebe.
  viewer  — só leitura.

O banco garante as regras que não podem falhar (isolamento entre empresas,
pelo menos um owner). Estas funções decidem as regras de papel na API.
"""

from typing import Literal

Role = Literal["owner", "admin", "manager", "seller", "viewer"]
InvitableRole = Literal["admin", "manager", "seller", "viewer"]

ROLES: tuple[Role, ...] = ("owner", "admin", "manager", "seller", "viewer")
MEMBER_MANAGERS: frozenset[str] = frozenset({"owner", "admin"})
# Configuram a operação: roteiros, agentes, campanhas.
OPERATION_MANAGERS: frozenset[str] = frozenset({"owner", "admin", "manager"})


class PermissionDenied(Exception):
    """A ação não é permitida para o papel do usuário."""


def require_member_manager(actor_role: str) -> None:
    if actor_role not in MEMBER_MANAGERS:
        raise PermissionDenied("apenas owner ou admin gerenciam membros e convites")


def check_invite(actor_role: str, invited_role: str) -> None:
    require_member_manager(actor_role)
    if invited_role == "owner":
        raise PermissionDenied("não é possível convidar como owner; promova um membro depois")


def check_role_change(actor_role: str, target_role: str, new_role: str) -> None:
    require_member_manager(actor_role)
    if "owner" in (target_role, new_role) and actor_role != "owner":
        raise PermissionDenied("apenas owner promove ou rebaixa owners")


def check_removal(*, actor_role: str, is_self: bool, target_role: str) -> None:
    if is_self:
        return  # qualquer membro pode sair; o banco impede o último owner de sair
    require_member_manager(actor_role)
    if target_role == "owner" and actor_role != "owner":
        raise PermissionDenied("apenas owner remove outro owner")
