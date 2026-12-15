"""Leitura das listas da operação (leads, campanhas, ligações, agentes) e resumo.

Consultas reais no banco, sempre dentro da empresa ativa (RLS). Até as fases
que criam esses dados, as listas voltam vazias: o painel mostra o que existe.
"""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from sdr_api.core.deps import OrgMember
from sdr_api.orgs.permissions import MEMBER_MANAGERS

router = APIRouter(tags=["operação"])

Limit = Annotated[int, Query(ge=1, le=200)]


class Page[T](BaseModel):
    items: list[T]
    total: int


class LeadOut(BaseModel):
    id: UUID
    full_name: str | None
    phone_e164: str
    source: str
    status: str
    score: int | None
    temperature: str | None
    attempts_count: int
    next_attempt_at: datetime | None
    created_at: datetime


class CampaignOut(BaseModel):
    id: UUID
    name: str
    source: str
    status: str
    created_at: datetime


class CallOut(BaseModel):
    id: UUID
    lead_id: UUID
    direction: str
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    billable_seconds: int | None
    created_at: datetime


class AgentOut(BaseModel):
    id: UUID
    name: str
    status: str
    voice_mode: str
    created_at: datetime


class SummaryOut(BaseModel):
    members: int
    pending_invitations: int | None  # None: o papel não pode ver convites
    leads: int
    campaigns: int
    calls: int
    agents: int


async def _page(member: OrgMember, items_sql: str, count_sql: str, limit: int) -> dict[str, Any]:
    rows = (await member.conn.execute(text(items_sql), {"limit": limit})).mappings().all()
    total = (await member.conn.execute(text(count_sql))).scalar_one()
    return {"items": [dict(r) for r in rows], "total": total}


@router.get("/orgs/{org_id}/leads", response_model=Page[LeadOut])
async def list_leads(member: OrgMember, limit: Limit = 50) -> dict[str, Any]:
    return await _page(
        member,
        """select id, full_name, phone_e164, source, status, score, temperature,
                  attempts_count, next_attempt_at, created_at
             from sdr.leads order by created_at desc limit :limit""",
        "select count(*) from sdr.leads",
        limit,
    )


@router.get("/orgs/{org_id}/campaigns", response_model=Page[CampaignOut])
async def list_campaigns(member: OrgMember, limit: Limit = 50) -> dict[str, Any]:
    return await _page(
        member,
        """select id, name, source, status, created_at
             from sdr.campaigns order by created_at desc limit :limit""",
        "select count(*) from sdr.campaigns",
        limit,
    )


@router.get("/orgs/{org_id}/calls", response_model=Page[CallOut])
async def list_calls(member: OrgMember, limit: Limit = 50) -> dict[str, Any]:
    return await _page(
        member,
        """select id, lead_id, direction, status, started_at, ended_at, billable_seconds,
                  created_at
             from sdr.calls order by created_at desc limit :limit""",
        "select count(*) from sdr.calls",
        limit,
    )


@router.get("/orgs/{org_id}/agents", response_model=Page[AgentOut])
async def list_agents(member: OrgMember, limit: Limit = 50) -> dict[str, Any]:
    return await _page(
        member,
        """select id, name, status, voice_mode, created_at
             from sdr.agents order by created_at desc limit :limit""",
        "select count(*) from sdr.agents",
        limit,
    )


@router.get("/orgs/{org_id}/summary", response_model=SummaryOut)
async def summary(member: OrgMember) -> SummaryOut:
    row = (
        (
            await member.conn.execute(
                text(
                    """select
                         (select count(*) from sdr.memberships
                           where org_id = sdr.current_org_id()) as members,
                         (select count(*) from sdr.invitations
                           where accepted_at is null and revoked_at is null
                             and expires_at > now()) as pending_invitations,
                         (select count(*) from sdr.leads) as leads,
                         (select count(*) from sdr.campaigns) as campaigns,
                         (select count(*) from sdr.calls) as calls,
                         (select count(*) from sdr.agents) as agents"""
                )
            )
        )
        .mappings()
        .one()
    )
    data = dict(row)
    if member.role not in MEMBER_MANAGERS:
        data["pending_invitations"] = None
    return SummaryOut(**data)
