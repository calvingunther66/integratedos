"""Data Backups (M): full-data backups with restic.

Where the **Backups** module snapshots the small hand-restorable state (DB +
config), this module backs up bulk data trees — user files, app volumes, whole
directories — to a restic repository (local disk, attached NAS, or a cloud /
rclone remote), as encrypted, deduplicated, browsable snapshots you can restore.

Long operations (init/backup/restore/forget) run as streaming jobs. Off a Pi a
mock driver keeps an in-memory repo so the whole flow works without restic.
"""

from __future__ import annotations

from typing import Annotated

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import db_session, get_db
from ..drivers.restic import MockResticDriver, get_restic_driver
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User
from ..modstate import require_module
from ..notify import notify
from ..scheduler import get_scheduler
from ..security.deps import client_ip, require_permission
from ..sysconfig import get_setting, set_setting

router = APIRouter(prefix="/api/vault", tags=["vault"], dependencies=[require_module("vault")])

_PERM = "datavault.manage"
VAULT_KEY = "datavault"
_JOB_ID = "data-backup"
DEFAULT_CONFIG = {
    "repo": "",
    "paths": [],
    "enabled": False,
    "cron": "0 2 * * *",
    "keep_last": 7,
    "keep_daily": 7,
}


async def get_config() -> dict:
    async with db_session() as db:
        cfg = await get_setting(db, VAULT_KEY, {})
    return {**DEFAULT_CONFIG, **(cfg or {})}


class ConfigBody(BaseModel):
    repo: str = Field(default="", max_length=512)
    paths: list[str] = Field(default_factory=list)
    enabled: bool = False
    cron: str = Field(default="0 2 * * *", min_length=1, max_length=64)
    keep_last: int = Field(default=7, ge=1, le=365)
    keep_daily: int = Field(default=7, ge=0, le=365)


class RestoreBody(BaseModel):
    snapshot_id: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=512)


def _register_schedule(cron: str) -> None:
    sched = get_scheduler()
    if sched.get_job(_JOB_ID):
        sched.remove_job(_JOB_ID)
    try:
        trigger = CronTrigger.from_crontab(cron)
    except ValueError:
        return
    sched.add_job(_scheduled_backup, trigger, id=_JOB_ID, replace_existing=True)


async def _scheduled_backup() -> None:
    cfg = await get_config()
    if cfg["enabled"]:
        await run_data_backup()


async def init_vault_schedule() -> None:
    cfg = await get_config()
    _register_schedule(cfg["cron"])


async def run_data_backup() -> str:
    """Run a data backup now. Returns a short summary (used by Automations too)."""
    cfg = await get_config()
    if not cfg["repo"] or not cfg["paths"]:
        return "data backup not configured"
    drv = get_restic_driver()
    if isinstance(drv, MockResticDriver):
        snap = drv.mock_backup(cfg["repo"], cfg["paths"])
        notify("backup", f"restic data snapshot {snap.id}")
        return snap.id
    job = await jobs.start(
        "restic backup", drv.backup_argv(cfg["repo"], cfg["paths"]),
        env=drv.env_for_job(cfg["repo"]), kind="vault",
    )
    return f"job {job.id}"


@router.get("/status", dependencies=[require_permission(_PERM)])
async def vault_status():
    drv = get_restic_driver()
    cfg = await get_config()
    initialized = await drv.is_initialized(cfg["repo"]) if cfg["repo"] else False
    return {
        "available": drv.available(),
        "mock": isinstance(drv, MockResticDriver),
        "config": cfg,
        "initialized": initialized,
    }


@router.post("/config")
async def set_config(
    body: ConfigBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        CronTrigger.from_crontab(body.cron)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid cron: {exc}")
    cfg = body.model_dump()
    cfg["paths"] = [p.strip() for p in cfg["paths"] if p.strip()]
    await set_setting(db, VAULT_KEY, cfg)
    _register_schedule(body.cron)
    await audit(db, "vault.config", f"repo={body.repo or '(unset)'} paths={len(cfg['paths'])}", user=user, ip=client_ip(request))
    return {"ok": True, "config": {**DEFAULT_CONFIG, **cfg}}


@router.post("/init")
async def init_repo(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    cfg = await get_config()
    if not cfg["repo"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Set a repository first")
    drv = get_restic_driver()
    await audit(db, "vault.init", cfg["repo"], user=user, ip=client_ip(request))
    if isinstance(drv, MockResticDriver):
        drv.mock_init(cfg["repo"])
        job = await jobs.start("restic init", ["echo", f"[mock] initialized {cfg['repo']}"], kind="vault")
    else:
        job = await jobs.start("restic init", drv.init_argv(cfg["repo"]), env=drv.env_for_job(cfg["repo"]), kind="vault")
    return {"job_id": job.id}


@router.post("/backup")
async def backup_now(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    cfg = await get_config()
    if not cfg["repo"] or not cfg["paths"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Set a repository and at least one path first")
    drv = get_restic_driver()
    await audit(db, "vault.backup", f"{len(cfg['paths'])} paths", user=user, ip=client_ip(request))
    if isinstance(drv, MockResticDriver):
        snap = drv.mock_backup(cfg["repo"], cfg["paths"])
        job = await jobs.start("restic backup", ["echo", f"[mock] snapshot {snap.id}"], kind="vault")
    else:
        job = await jobs.start("restic backup", drv.backup_argv(cfg["repo"], cfg["paths"]), env=drv.env_for_job(cfg["repo"]), kind="vault")
    return {"job_id": job.id}


@router.get("/snapshots", dependencies=[require_permission(_PERM)])
async def list_snapshots():
    cfg = await get_config()
    if not cfg["repo"]:
        return {"snapshots": []}
    drv = get_restic_driver()
    snaps = await drv.snapshots(cfg["repo"])
    return {"snapshots": [{"id": s.id, "time": s.time, "paths": s.paths, "hostname": s.hostname} for s in snaps]}


@router.post("/restore")
async def restore(
    body: RestoreBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    cfg = await get_config()
    if not cfg["repo"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No repository configured")
    drv = get_restic_driver()
    await audit(db, "vault.restore", f"{body.snapshot_id} → {body.target}", user=user, ip=client_ip(request))
    if isinstance(drv, MockResticDriver):
        job = await jobs.start("restic restore", ["echo", f"[mock] restored {body.snapshot_id} to {body.target}"], kind="vault")
    else:
        job = await jobs.start("restic restore", drv.restore_argv(cfg["repo"], body.snapshot_id, body.target), env=drv.env_for_job(cfg["repo"]), kind="vault")
    return {"job_id": job.id}


@router.post("/forget")
async def forget(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    cfg = await get_config()
    if not cfg["repo"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No repository configured")
    drv = get_restic_driver()
    await audit(db, "vault.forget", f"keep_last={cfg['keep_last']} keep_daily={cfg['keep_daily']}", user=user, ip=client_ip(request))
    if isinstance(drv, MockResticDriver):
        drv.mock_forget(cfg["repo"], int(cfg["keep_last"]))
        job = await jobs.start("restic forget", ["echo", "[mock] pruned old snapshots"], kind="vault")
    else:
        job = await jobs.start("restic forget", drv.forget_argv(cfg["repo"], int(cfg["keep_last"]), int(cfg["keep_daily"])), env=drv.env_for_job(cfg["repo"]), kind="vault")
    return {"job_id": job.id}


@router.get("/jobs", dependencies=[require_permission(_PERM)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("vault")]}


add_job_ws(router, "/jobs/{job_id}/ws", _PERM)
