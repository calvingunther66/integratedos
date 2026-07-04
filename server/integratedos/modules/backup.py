"""Backups: on-demand and scheduled snapshots of the system state.

A backup is a tar.gz containing the SQLite database, the config env (when
readable), and each installed app's compose file + declared config — the
small, hand-restorable state. Bulk data (user files, app volumes) is left to
external backup tooling; see docs. Retention prunes old archives.
"""

from __future__ import annotations

import re
import tarfile
import time
from pathlib import Path
from typing import Annotated

import anyio
from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..appcatalog import CATALOG
from ..audit import audit
from ..config import settings
from ..db import db_session, get_db
from ..models import User
from ..modstate import require_module
from ..notify import notify
from ..scheduler import get_scheduler
from ..security.deps import client_ip, require_permission
from ..sysconfig import get_setting, set_setting

router = APIRouter(prefix="/api/backup", tags=["backup"], dependencies=[require_module("backup")])

_PERM = "backups.manage"
_NAME_RE = re.compile(r"^integratedos-backup-\d{8}-\d{6}\.tar\.gz$")
BACKUP_KEY = "backup"
DEFAULT_BACKUP_CONFIG = {"enabled": False, "cron": "30 3 * * *", "keep": 14}
_JOB_ID = "system-backup"


def backups_dir() -> Path:
    d = settings.data_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _make_backup_sync(keep: int) -> str:
    """Build the archive and prune old ones. Runs in a worker thread."""
    dest_dir = backups_dir()
    name = f"integratedos-backup-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    dest = dest_dir / name

    db_path = settings.data_dir / "integratedos.db"
    config_env = Path("/etc/integratedos/config.env")

    with tarfile.open(dest, "w:gz") as tar:
        if db_path.exists():
            tar.add(db_path, arcname="integratedos.db")
        if config_env.is_file():
            try:
                tar.add(config_env, arcname="config.env")
            except PermissionError:
                pass
        for spec in CATALOG:
            proj = settings.apps_data_dir / spec.key
            compose = proj / "docker-compose.yml"
            if compose.exists():
                tar.add(compose, arcname=f"apps/{spec.key}/docker-compose.yml")
            if spec.config_file and (proj / spec.config_file).exists():
                tar.add(proj / spec.config_file, arcname=f"apps/{spec.key}/{spec.config_file}")

    # Retention: newest `keep` archives survive.
    archives = sorted(dest_dir.glob("integratedos-backup-*.tar.gz"), key=lambda p: p.name, reverse=True)
    for old in archives[max(keep, 1):]:
        old.unlink(missing_ok=True)
    return name


async def run_backup() -> str:
    async with db_session() as db:
        cfg = {**DEFAULT_BACKUP_CONFIG, **(await get_setting(db, BACKUP_KEY, {}) or {})}
    name = await anyio.to_thread.run_sync(_make_backup_sync, int(cfg["keep"]))
    notify("backup", f"Backup created: {name}")
    return name


async def scheduled_backup() -> None:
    async with db_session() as db:
        cfg = {**DEFAULT_BACKUP_CONFIG, **(await get_setting(db, BACKUP_KEY, {}) or {})}
    if cfg["enabled"]:
        await run_backup()


def register_backup_job(cron: str) -> None:
    sched = get_scheduler()
    if sched.get_job(_JOB_ID):
        sched.remove_job(_JOB_ID)
    try:
        trigger = CronTrigger.from_crontab(cron)
    except ValueError:
        return
    sched.add_job(scheduled_backup, trigger, id=_JOB_ID, replace_existing=True)


async def init_backup_schedule() -> None:
    """Called from app lifespan after the scheduler starts."""
    async with db_session() as db:
        cfg = {**DEFAULT_BACKUP_CONFIG, **(await get_setting(db, BACKUP_KEY, {}) or {})}
    register_backup_job(cfg["cron"])


class BackupConfigBody(BaseModel):
    enabled: bool
    cron: str = Field(min_length=1, max_length=64)
    keep: int = Field(ge=1, le=365)


@router.get("", dependencies=[require_permission(_PERM)])
async def list_backups(db: Annotated[AsyncSession, Depends(get_db)]):
    cfg = {**DEFAULT_BACKUP_CONFIG, **(await get_setting(db, BACKUP_KEY, {}) or {})}
    items = []
    for p in sorted(backups_dir().glob("integratedos-backup-*.tar.gz"), reverse=True):
        st = p.stat()
        items.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime})
    return {"backups": items, "config": cfg}


@router.post("/run")
async def backup_now(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    name = await run_backup()
    await audit(db, "backup.created", name, user=user, ip=client_ip(request))
    return {"ok": True, "name": name}


@router.get("/download", dependencies=[require_permission(_PERM)])
async def download_backup(name: str):
    if not _NAME_RE.match(name):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad backup name")
    path = backups_dir() / name
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup not found")
    return FileResponse(path, filename=name, media_type="application/gzip")


@router.delete("/{name}")
async def delete_backup(
    name: str,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not _NAME_RE.match(name):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad backup name")
    path = backups_dir() / name
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup not found")
    path.unlink()
    await audit(db, "backup.deleted", name, user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/config")
async def set_backup_config(
    body: BackupConfigBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        CronTrigger.from_crontab(body.cron)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid cron expression: {exc}")
    cfg = {"enabled": body.enabled, "cron": body.cron, "keep": body.keep}
    await set_setting(db, BACKUP_KEY, cfg)
    register_backup_job(body.cron)
    await audit(db, "backup.config", f"enabled={body.enabled} cron={body.cron} keep={body.keep}", user=user, ip=client_ip(request))
    return {"ok": True, "config": cfg}
