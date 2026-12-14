"""Endpoints de saúde: liveness (processo vivo) e readiness (dependências respondendo)."""

import asyncio
import logging
from collections.abc import Awaitable
from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from sdr_api.core.resources import Resources

router = APIRouter(tags=["health"])
logger = logging.getLogger("sdr_api.health")


class CheckResult(BaseModel):
    status: Literal["ok", "error"]
    error: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ok", "error"]
    checks: dict[str, CheckResult]


@router.get("/health", summary="Liveness")
async def health() -> dict[str, str]:
    return {"status": "ok"}


async def _check(name: str, coro: Awaitable[object], limit_s: float) -> CheckResult:
    try:
        async with asyncio.timeout(limit_s):
            await coro
        return CheckResult(status="ok")
    except Exception as exc:  # qualquer falha deixa a API "não pronta"
        # Só o tipo do erro vai na resposta pública; o detalhe fica no log.
        logger.warning("readiness_check_failed", extra={"check": name, "error": repr(exc)})
        return CheckResult(status="error", error=type(exc).__name__)


async def _ping_db(resources: Resources) -> None:
    async with resources.engine.connect() as conn:
        await conn.execute(text("select 1"))


@router.get("/health/ready", summary="Readiness", response_model=ReadinessResponse)
async def ready(request: Request, response: Response) -> ReadinessResponse:
    resources: Resources = request.app.state.resources
    timeout = request.app.state.settings.health_check_timeout_seconds
    db, redis = await asyncio.gather(
        _check("database", _ping_db(resources), timeout),
        _check("redis", resources.redis.ping(), timeout),
    )
    checks = {"database": db, "redis": redis}
    healthy = all(c.status == "ok" for c in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ok" if healthy else "error", checks=checks)
