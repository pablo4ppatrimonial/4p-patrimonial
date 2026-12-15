"""Trilha de auditoria da empresa: só leitura, só owner e admin.

As linhas são gravadas pelo gatilho `sdr.audit_row_change` em cada mudança das
tabelas sensíveis (membros, convites, segredos, integrações, telefonia,
políticas de ligação, bloqueios, consentimentos). A API não grava nem altera.
"""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import text

from sdr_api.core.deps import OrgMember
from sdr_api.orgs.permissions import MEMBER_MANAGERS

router = APIRouter(tags=["auditoria"])


class AuditEntry(BaseModel):
    id: int
    created_at: datetime
    actor_type: str
    actor_user_id: UUID | None
    actor_name: str | None
    actor_email: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    diff: dict[str, Any] | None
    ip: str | None
    request_id: str | None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    # Passe como `before_id` para a página seguinte (mais antiga); None = fim.
    next_before_id: int | None


@router.get("/orgs/{org_id}/audit-logs", response_model=AuditPage)
async def list_audit_logs(
    member: OrgMember,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> AuditPage:
    if member.role not in MEMBER_MANAGERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "apenas owner ou admin veem a auditoria")
    rows = (
        await member.conn.execute(
            text(
                """
                select a.id, a.created_at, a.actor_type, a.actor_user_id,
                       p.full_name as actor_name, p.email::text as actor_email,
                       a.action, a.entity_type, a.entity_id, a.diff,
                       host(a.ip) as ip, a.request_id
                  from sdr.audit_logs a
                  left join sdr.profiles p on p.id = a.actor_user_id
                 where a.org_id = sdr.current_org_id()
                   and (cast(:before as bigint) is null or a.id < :before)
                 order by a.id desc
                 limit :limit
                """
            ),
            {"before": before_id, "limit": limit + 1},
        )
    ).mappings()
    items = [AuditEntry(**row) for row in rows]
    has_more = len(items) > limit
    items = items[:limit]
    return AuditPage(items=items, next_before_id=items[-1].id if has_more else None)
