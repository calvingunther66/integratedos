"""Live system update: inspect the deployed git checkout, pull, rebuild, restart.

The heavy work runs as a streaming job (see jobs.py) so the UI shows live
output. The update script is deploy/update.sh in the repo, which rebuilds the
venv + frontend and restarts the service.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from .. import __version__
from ..audit import audit
from ..config import settings
from ..db import get_db
from ..gitutil import git, status as git_status
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User
from ..modstate import require_module
from ..security.deps import client_ip, require_permission
from fastapi import Depends

router = APIRouter(prefix="/api/update", tags=["update"], dependencies=[require_module("update")])

_PERM = "system.update"


@router.get("/status", dependencies=[require_permission(_PERM)])
async def status_endpoint():
    st = await git_status(settings.repo_dir)
    return {"version": __version__, "repo_dir": str(settings.repo_dir), "git": st}


@router.post("/check", dependencies=[require_permission(_PERM)])
async def check_for_updates():
    """Fetch from origin and report how many commits behind we are."""
    code, out = await git(settings.repo_dir, "fetch", "--quiet", "origin")
    if code != 0:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"git fetch failed: {out[:300]}")
    st = await git_status(settings.repo_dir)
    return {"git": st, "update_available": st.get("behind", 0) > 0}


@router.post("/run")
async def run_update(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Pull latest and run deploy/update.sh as a streaming job."""
    running = [j for j in jobs.list("update") if j.status == "running"]
    if running:
        return {"job_id": running[0].id, "already_running": True}
    await audit(db, "update.run", user=user, ip=client_ip(request))
    from ..notify import notify

    notify("update.run", f"System update started by {user.username}")
    script = settings.repo_dir / "deploy" / "update.sh"
    command = ["sudo", "-n", "bash", str(script)]
    job = await jobs.start("System update", command, cwd=str(settings.repo_dir), kind="update")
    return {"job_id": job.id, "already_running": False}


@router.post("/restart")
async def restart(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await audit(db, "update.restart", user=user, ip=client_ip(request))
    job = await jobs.start("Restart service", settings.restart_command.split(), kind="update")
    return {"job_id": job.id}


@router.get("/jobs", dependencies=[require_permission(_PERM)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("update")]}


add_job_ws(router, "/jobs/{job_id}/ws", _PERM)
