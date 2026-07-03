from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import get_db
from ..drivers.systemd import get_systemd_driver
from ..models import User
from ..security.deps import client_ip, require_permission

from ..modstate import require_module

router = APIRouter(prefix="/api/power", tags=["power"], dependencies=[require_module("power")])


class ServiceAction(BaseModel):
    unit: str = Field(max_length=128)
    action: str = Field(pattern="^(start|stop|restart)$")


def _check_unit(unit: str) -> str:
    allow = settings.service_allowlist_set
    unit = unit.removesuffix(".service")
    if "*" not in allow and unit not in allow:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Unit '{unit}' is not in the allowlist")
    if not unit.replace("-", "").replace("_", "").replace("@", "").replace(".", "").isalnum():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad unit name")
    return unit


@router.post("/reboot")
async def reboot(
    user: Annotated[User, require_permission("power.use")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await audit(db, "power.reboot", user=user, ip=client_ip(request))
    from ..notify import notify

    notify("power", f"Reboot triggered by {user.username}")
    code, out = await get_systemd_driver().power("reboot")
    if code != 0:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, out[:500])
    return {"ok": True}


@router.post("/shutdown")
async def shutdown(
    user: Annotated[User, require_permission("power.use")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await audit(db, "power.shutdown", user=user, ip=client_ip(request))
    from ..notify import notify

    notify("power", f"Shutdown triggered by {user.username}")
    code, out = await get_systemd_driver().power("poweroff")
    if code != 0:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, out[:500])
    return {"ok": True}


@router.get("/services", dependencies=[require_permission("services.manage")])
async def services():
    units = await get_systemd_driver().list_units(settings.service_allowlist_set - {"*"})
    return {"services": [u.__dict__ for u in units]}


@router.post("/services/action")
async def service_action(
    body: ServiceAction,
    user: Annotated[User, require_permission("services.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    unit = _check_unit(body.unit)
    await audit(db, "services.action", f"{body.action} {unit}", user=user, ip=client_ip(request))
    code, out = await get_systemd_driver().control(body.action, unit)
    if code != 0:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, out[:500])
    return {"ok": True, "output": out[:2000]}


@router.get("/services/logs", dependencies=[require_permission("services.manage")])
async def service_logs(unit: str, lines: int = 200):
    unit = _check_unit(unit)
    out = await get_systemd_driver().logs(unit, min(lines, 1000))
    return {"unit": unit, "logs": out[-100_000:]}
