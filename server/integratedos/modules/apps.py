"""Apps & Smart Home: install and control self-hosted apps in Docker.

Each app is a docker-compose project under ``settings.apps_data_dir/<key>``.
Install writes the compose file (+ any seed config), then ``up`` runs as a
streaming job. Home Assistant is the smart-home hub used to bridge Google Nest
devices to Apple HomeKit (docs/SMARTHOME.md).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..appcatalog import CATALOG, CATALOG_BY_KEY, SEED_FILES
from ..audit import audit
from ..config import settings
from ..db import get_db
from ..drivers.docker import MockDockerDriver, get_docker_driver
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User
from ..modstate import require_module
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/apps", tags=["apps"], dependencies=[require_module("apps")])

_USE = "apps.use"
_MANAGE = "apps.manage"


class ActionBody(BaseModel):
    action: str = Field(pattern="^(up|down|restart|pull)$")


class ConfigBody(BaseModel):
    content: str = Field(max_length=512 * 1024)


def _spec(key: str):
    spec = CATALOG_BY_KEY.get(key)
    if spec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown app")
    return spec


@router.get("/status", dependencies=[require_permission(_USE)])
async def docker_status():
    drv = get_docker_driver()
    return {"docker_available": drv.available(), "mock": isinstance(drv, MockDockerDriver)}


@router.get("/catalog", dependencies=[require_permission(_USE)])
async def catalog():
    drv = get_docker_driver()
    out = []
    for spec in CATALOG:
        st = await drv.state(spec.key)
        out.append(
            {
                "key": spec.key,
                "name": spec.name,
                "category": spec.category,
                "description": spec.description,
                "default_port": spec.default_port,
                "installed": drv.is_installed(spec.key),
                "running": st.running,
                "status": st.status,
                "has_config": spec.config_file is not None,
                "docs": spec.docs,
            }
        )
    return {"apps": out}


@router.post("/{key}/install")
async def install_app(
    key: str,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    spec = _spec(key)
    drv = get_docker_driver()
    proj = drv.project_dir(key)
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "docker-compose.yml").write_text(spec.compose)
    for rel, content in SEED_FILES.get(key, {}).items():
        dest = proj / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_text(content)
    await audit(db, "apps.install", key, user=user, ip=client_ip(request))

    if isinstance(drv, MockDockerDriver):
        await drv.run_mock_action(key, "up")
        job = await jobs.start(f"Install {spec.name}", ["echo", f"[mock] installed and started {key}"], kind="apps")
    else:
        job = await jobs.start(
            f"Install {spec.name}",
            drv.compose_command_for_job(key, "up"),
            cwd=str(proj),
            kind="apps",
        )
    return {"job_id": job.id}


@router.post("/{key}/action")
async def app_action(
    key: str,
    body: ActionBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _spec(key)
    drv = get_docker_driver()
    if not drv.is_installed(key):
        raise HTTPException(status.HTTP_409_CONFLICT, "App is not installed")
    await audit(db, "apps.action", f"{body.action} {key}", user=user, ip=client_ip(request))
    if isinstance(drv, MockDockerDriver):
        await drv.run_mock_action(key, body.action)
        job = await jobs.start(f"{body.action} {key}", ["echo", f"[mock] {body.action} {key}"], kind="apps")
    else:
        job = await jobs.start(
            f"{body.action} {key}",
            drv.compose_command_for_job(key, body.action),
            cwd=str(drv.project_dir(key)),
            kind="apps",
        )
    return {"job_id": job.id}


@router.delete("/{key}")
async def uninstall_app(
    key: str,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _spec(key)
    drv = get_docker_driver()
    if not drv.is_installed(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not installed")
    await audit(db, "apps.uninstall", key, user=user, ip=client_ip(request))
    if isinstance(drv, MockDockerDriver):
        await drv.run_mock_action(key, "down")
        job = await jobs.start(f"Remove {key}", ["echo", f"[mock] removed {key}"], kind="apps")
    else:
        job = await jobs.start(
            f"Remove {key}",
            drv.compose_command_for_job(key, "down"),
            cwd=str(drv.project_dir(key)),
            kind="apps",
        )
    return {"job_id": job.id}


@router.get("/{key}/logs", dependencies=[require_permission(_USE)])
async def app_logs(key: str, tail: int = 200):
    _spec(key)
    drv = get_docker_driver()
    if not drv.is_installed(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not installed")
    return {"logs": await drv.logs(key, min(tail, 2000))}


@router.get("/{key}/config", dependencies=[require_permission(_MANAGE)])
async def get_config(key: str):
    spec = _spec(key)
    if not spec.config_file:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "App has no editable config")
    path = get_docker_driver().project_dir(key) / spec.config_file
    if not path.exists():
        return {"content": "", "exists": False, "path": spec.config_file}
    return {"content": path.read_text(), "exists": True, "path": spec.config_file}


@router.post("/{key}/config")
async def set_config(
    key: str,
    body: ConfigBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    spec = _spec(key)
    if not spec.config_file:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "App has no editable config")
    path: Path = get_docker_driver().project_dir(key) / spec.config_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.content)
    await audit(db, "apps.config", f"{key}:{spec.config_file}", user=user, ip=client_ip(request))
    return {"ok": True}


@router.get("/jobs", dependencies=[require_permission(_USE)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("apps")]}


add_job_ws(router, "/jobs/{job_id}/ws", _USE)
