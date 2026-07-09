"""Container Manager (F): Portainer-lite control of all Docker containers/images.

Complements the Apps and Game Servers modules (which manage compose projects) by
giving a raw view of everything Docker is running on the host: list containers
and images, start/stop/restart/remove, view logs, and pull/remove images.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..drivers.dockerctl import MockDockerControlDriver, get_dockerctl_driver
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User
from ..modstate import require_module
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/containers", tags=["containers"], dependencies=[require_module("containers")])

_USE = "containers.use"
_MANAGE = "containers.manage"


class ActionBody(BaseModel):
    action: str = Field(pattern="^(start|stop|restart|remove)$")


class PullBody(BaseModel):
    image: str = Field(min_length=1, max_length=256, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@-]*$")


@router.get("/status", dependencies=[require_permission(_USE)])
async def status_():
    drv = get_dockerctl_driver()
    return {"docker_available": drv.available(), "mock": isinstance(drv, MockDockerControlDriver)}


@router.get("", dependencies=[require_permission(_USE)])
async def list_containers():
    drv = get_dockerctl_driver()
    cs = await drv.containers()
    return {"containers": [
        {"id": c.id, "name": c.name, "image": c.image, "state": c.state, "status": c.status, "ports": c.ports}
        for c in cs
    ]}


@router.get("/images", dependencies=[require_permission(_USE)])
async def list_images():
    drv = get_dockerctl_driver()
    imgs = await drv.images()
    return {"images": [
        {"id": i.id, "repository": i.repository, "tag": i.tag, "size": i.size} for i in imgs
    ]}


@router.get("/{container_id}/logs", dependencies=[require_permission(_USE)])
async def container_logs(container_id: str, tail: int = 200):
    drv = get_dockerctl_driver()
    return {"logs": await drv.logs(container_id, min(tail, 2000))}


@router.post("/{container_id}/action")
async def container_action(
    container_id: str,
    body: ActionBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_dockerctl_driver()
    code, out = await drv.action(body.action, container_id)
    await audit(db, "containers.action", f"{body.action} {container_id}", user=user, ip=client_ip(request))
    if code != 0:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, out.strip() or "docker error")
    return {"ok": True, "output": out}


@router.post("/pull")
async def pull_image(
    body: PullBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_dockerctl_driver()
    await audit(db, "containers.pull", body.image, user=user, ip=client_ip(request))
    if isinstance(drv, MockDockerControlDriver):
        job = await jobs.start(f"pull {body.image}", ["echo", f"[mock] pulled {body.image}"], kind="containers")
    else:
        job = await jobs.start(f"pull {body.image}", drv.pull_argv(body.image), kind="containers")
    return {"job_id": job.id}


@router.delete("/images/{image_id}")
async def remove_image(
    image_id: str,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_dockerctl_driver()
    code, out = await drv.remove_image(image_id)
    await audit(db, "containers.rmi", image_id, user=user, ip=client_ip(request))
    if code != 0:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, out.strip() or "docker error")
    return {"ok": True}


@router.get("/jobs", dependencies=[require_permission(_USE)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("containers")]}


add_job_ws(router, "/jobs/{job_id}/ws", _USE)
