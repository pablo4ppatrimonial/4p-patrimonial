"""Roteiros SPIN da empresa, com versões.

Regras:
- Todos os membros leem; owner, admin e manager editam.
- Rascunho pode ser editado e excluído. A versão publicada é imutável (o banco
  garante): para mudar, cria-se uma nova versão a partir de qualquer outra.
- Publicar uma versão despublica a anterior do mesmo nome, na mesma transação.
- O conteúdo é validado por sdr_core.spin.SpinScript antes de ir ao banco.
"""

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from sdr_api.core.db import MemberContext, sqlstate
from sdr_api.core.deps import OrgMember
from sdr_api.orgs.permissions import OPERATION_MANAGERS
from sdr_core.spin import ScriptError, SpinScript, example_script_dict

router = APIRouter(tags=["roteiros"])


class StageIn(BaseModel):
    objectives: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)


class ObjectionIn(BaseModel):
    objection: str = ""
    response: str = ""


class ScriptIn(BaseModel):
    name: str
    company_context: str
    icp: str | None = None
    stages: dict[str, StageIn]
    objection_handlers: list[ObjectionIn] = Field(default_factory=list)
    forbidden_topics: list[str] = Field(default_factory=list)


class VersionOut(BaseModel):
    id: UUID
    version: int
    is_published: bool
    updated_at: datetime


class ScriptSummary(BaseModel):
    id: UUID
    name: str
    version: int
    is_published: bool
    created_at: datetime
    updated_at: datetime


class ScriptOut(ScriptSummary):
    company_context: str
    icp: str | None
    stages: dict[str, Any]
    objection_handlers: list[dict[str, str]]
    forbidden_topics: list[str]
    versions: list[VersionOut]


class ScriptList(BaseModel):
    items: list[ScriptSummary]
    can_edit: bool


_SELECT = text(
    """select id, name, version, is_published, created_at, updated_at, company_context, icp,
              stages, objection_handlers, forbidden_topics
         from sdr.spin_scripts where id = :id"""
)
_SELECT_FOR_UPDATE = text(
    """select id, name, version, is_published, created_at, updated_at, company_context, icp,
              stages, objection_handlers, forbidden_topics
         from sdr.spin_scripts where id = :id for update"""
)


def _require_editor(member: MemberContext) -> None:
    if member.role not in OPERATION_MANAGERS:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "apenas owner, admin ou manager editam roteiros"
        )


def _validate(body: ScriptIn) -> SpinScript:
    try:
        return SpinScript.from_dict(body.model_dump())
    except ScriptError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _content_params(script: SpinScript) -> dict[str, Any]:
    data = script.to_dict()
    return {
        "company_context": data["company_context"],
        "icp": data["icp"],
        "stages": json.dumps(data["stages"]),
        "objection_handlers": json.dumps(data["objection_handlers"]),
        "forbidden_topics": json.dumps(data["forbidden_topics"]),
    }


def _raise_published(exc: DBAPIError) -> None:
    if sqlstate(exc) == "P0001":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "a versão publicada não pode ser alterada nem excluída; crie uma nova versão",
        ) from exc


async def _load(member: MemberContext, script_id: UUID, *, lock: bool = False) -> dict[str, Any]:
    row = (
        (await member.conn.execute(_SELECT_FOR_UPDATE if lock else _SELECT, {"id": script_id}))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Roteiro não encontrado")
    return dict(row)


async def _out(member: MemberContext, script_id: UUID) -> ScriptOut:
    row = await _load(member, script_id)
    versions = (
        (
            await member.conn.execute(
                text(
                    """select id, version, is_published, updated_at from sdr.spin_scripts
                        where name = :name order by version desc"""
                ),
                {"name": row["name"]},
            )
        )
        .mappings()
        .all()
    )
    return ScriptOut(**row, versions=[VersionOut(**v) for v in versions])


@router.get("/orgs/{org_id}/spin-scripts", response_model=ScriptList)
async def list_scripts(member: OrgMember) -> ScriptList:
    rows = (
        (
            await member.conn.execute(
                text(
                    """select id, name, version, is_published, created_at, updated_at
                         from sdr.spin_scripts order by lower(name), version desc"""
                )
            )
        )
        .mappings()
        .all()
    )
    return ScriptList(
        items=[ScriptSummary(**r) for r in rows], can_edit=member.role in OPERATION_MANAGERS
    )


@router.get("/orgs/{org_id}/spin-scripts/template")
async def script_template(member: OrgMember) -> dict[str, Any]:
    """Modelo inicial do editor (textos genéricos para a empresa substituir)."""
    return example_script_dict()


@router.post(
    "/orgs/{org_id}/spin-scripts", response_model=ScriptOut, status_code=status.HTTP_201_CREATED
)
async def create_script(body: ScriptIn, member: OrgMember) -> ScriptOut:
    _require_editor(member)
    script = _validate(body)
    try:
        async with member.conn.begin_nested():
            script_id = (
                await member.conn.execute(
                    text(
                        """insert into sdr.spin_scripts
                             (org_id, name, version, company_context, icp, stages,
                              objection_handlers, forbidden_topics, created_by)
                           values (sdr.current_org_id(), :name, 1, :company_context, :icp,
                                   cast(:stages as jsonb), cast(:objection_handlers as jsonb),
                                   cast(:forbidden_topics as jsonb), :user_id)
                           returning id"""
                    ),
                    {"name": script.name, "user_id": member.user_id, **_content_params(script)},
                )
            ).scalar_one()
    except DBAPIError as exc:
        if sqlstate(exc) == "23505":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "já existe um roteiro com esse nome; abra-o para criar uma nova versão",
            ) from exc
        raise
    return await _out(member, script_id)


@router.get("/orgs/{org_id}/spin-scripts/{script_id}", response_model=ScriptOut)
async def get_script(script_id: UUID, member: OrgMember) -> ScriptOut:
    return await _out(member, script_id)


def _same_name(current: dict[str, Any], script: SpinScript) -> None:
    if script.name != current["name"]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "o nome de um roteiro não muda entre versões; crie um roteiro novo",
        )


@router.put("/orgs/{org_id}/spin-scripts/{script_id}", response_model=ScriptOut)
async def update_draft(script_id: UUID, body: ScriptIn, member: OrgMember) -> ScriptOut:
    _require_editor(member)
    script = _validate(body)
    current = await _load(member, script_id, lock=True)
    _same_name(current, script)
    if current["is_published"]:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "esta versão está publicada e não pode ser alterada; crie uma nova versão",
        )
    try:
        async with member.conn.begin_nested():
            await member.conn.execute(
                text(
                    """update sdr.spin_scripts
                          set company_context = :company_context, icp = :icp,
                              stages = cast(:stages as jsonb),
                              objection_handlers = cast(:objection_handlers as jsonb),
                              forbidden_topics = cast(:forbidden_topics as jsonb)
                        where id = :id"""
                ),
                {"id": script_id, **_content_params(script)},
            )
    except DBAPIError as exc:
        _raise_published(exc)
        raise
    return await _out(member, script_id)


@router.post(
    "/orgs/{org_id}/spin-scripts/{script_id}/versions",
    response_model=ScriptOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_version(script_id: UUID, body: ScriptIn, member: OrgMember) -> ScriptOut:
    """Nova versão (rascunho) com o conteúdo enviado, a partir de qualquer versão."""
    _require_editor(member)
    script = _validate(body)
    current = await _load(member, script_id)
    _same_name(current, script)
    try:
        async with member.conn.begin_nested():
            new_id = (
                await member.conn.execute(
                    text(
                        """insert into sdr.spin_scripts
                             (org_id, name, version, company_context, icp, stages,
                              objection_handlers, forbidden_topics, created_by)
                           select sdr.current_org_id(), :name, max(version) + 1,
                                  :company_context, :icp, cast(:stages as jsonb),
                                  cast(:objection_handlers as jsonb),
                                  cast(:forbidden_topics as jsonb), :user_id
                             from sdr.spin_scripts where name = :name
                           returning id"""
                    ),
                    {"name": script.name, "user_id": member.user_id, **_content_params(script)},
                )
            ).scalar_one()
    except DBAPIError as exc:
        if sqlstate(exc) == "23505":
            raise HTTPException(
                status.HTTP_409_CONFLICT, "outra versão foi criada ao mesmo tempo; tente de novo"
            ) from exc
        raise
    return await _out(member, new_id)


@router.post("/orgs/{org_id}/spin-scripts/{script_id}/publish", response_model=ScriptOut)
async def publish(script_id: UUID, member: OrgMember) -> ScriptOut:
    _require_editor(member)
    current = await _load(member, script_id, lock=True)
    if not current["is_published"]:
        # Trava as versões do mesmo nome: duas publicações simultâneas não se cruzam.
        await member.conn.execute(
            text("select id from sdr.spin_scripts where name = :name for update"),
            {"name": current["name"]},
        )
        await member.conn.execute(
            text(
                """update sdr.spin_scripts set is_published = false
                    where name = :name and is_published"""
            ),
            {"name": current["name"]},
        )
        await member.conn.execute(
            text("update sdr.spin_scripts set is_published = true where id = :id"),
            {"id": script_id},
        )
    return await _out(member, script_id)


@router.delete("/orgs/{org_id}/spin-scripts/{script_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_draft(script_id: UUID, member: OrgMember) -> Response:
    _require_editor(member)
    current = await _load(member, script_id, lock=True)
    if current["is_published"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "a versão publicada não pode ser excluída")
    try:
        async with member.conn.begin_nested():
            await member.conn.execute(
                text("delete from sdr.spin_scripts where id = :id"), {"id": script_id}
            )
    except DBAPIError as exc:
        _raise_published(exc)
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)
