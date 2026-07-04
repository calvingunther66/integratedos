"""Dev Studio: edit IntegratedOS on the device, test, and push to git.

Everything happens inside an editable *workspace* clone
(``settings.dev_workspace``) that is separate from the running deployment, so
work in progress never affects the live service until it's pulled by an
update. The workspace terminal can launch the Claude Code CLI (``claude``) so
the assistant can modify code and run tests on the device before you push.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import db_session, get_db
from ..gitutil import git, status as git_status
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User
from ..modstate import require_module
from ..security.deps import client_ip, require_permission, ws_current_user

router = APIRouter(prefix="/api/dev", tags=["dev"], dependencies=[require_module("dev")])

_PERM = "dev.use"
_TEXT_MAX = 1024 * 1024


def _resolve(rel: str) -> Path:
    """Resolve a workspace-relative path, refusing escapes and .git."""
    root = settings.dev_workspace.resolve()
    target = (root / rel.lstrip("/")).resolve()
    if target != root and not target.is_relative_to(root):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Path escapes the workspace")
    if ".git" in target.relative_to(root).parts if target != root else False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The .git directory is read-only here")
    return target


async def _claude_available() -> bool:
    try:
        proc = await asyncio.create_subprocess_exec(
            settings.claude_bin, "--version",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), 5)
        return proc.returncode == 0
    except (OSError, asyncio.TimeoutError):
        return False


class WriteBody(BaseModel):
    path: str
    content: str = Field(max_length=_TEXT_MAX)


class CommitBody(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    push: bool = False


class GitRefBody(BaseModel):
    branch: str = Field(default="", max_length=128)


@router.get("/status", dependencies=[require_permission(_PERM)])
async def dev_status():
    ws = settings.dev_workspace
    exists = ws.exists() and (ws / ".git").exists()
    git_info = await git_status(ws) if exists else {"is_repo": False}
    return {
        "workspace": str(ws),
        "exists": exists,
        "claude_available": await _claude_available(),
        "claude_bin": settings.claude_bin,
        "git": git_info,
    }


@router.post("/setup")
async def setup_workspace(
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create the workspace by cloning the repo (or the deployed tree's origin)."""
    ws = settings.dev_workspace
    if (ws / ".git").exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Workspace already set up")
    # Prefer an explicit remote; otherwise read origin from the deployed checkout.
    remote = settings.dev_repo_url
    if not remote:
        code, out = await git(settings.repo_dir, "remote", "get-url", "origin")
        remote = out.strip() if code == 0 else ""
    if not remote:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No git remote known; set INTEGRATEDOS_DEV_REPO_URL")
    ws.parent.mkdir(parents=True, exist_ok=True)
    await audit(db, "dev.setup", remote, user=user, ip=client_ip(request))
    job = await jobs.start("Clone workspace", ["git", "clone", remote, str(ws)], kind="dev")
    return {"job_id": job.id}


@router.post("/pull")
async def pull_workspace(user: Annotated[User, require_permission(_PERM)]):
    ws = settings.dev_workspace
    if not (ws / ".git").exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Workspace not set up")
    job = await jobs.start("git pull", ["git", "pull", "--ff-only"], cwd=str(ws), kind="dev")
    return {"job_id": job.id}


@router.get("/tree", dependencies=[require_permission(_PERM)])
async def tree(path: str = ""):
    base = _resolve(path)
    if not base.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a directory")
    entries = []
    for p in sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if p.name == ".git":
            continue
        entries.append({"name": p.name, "is_dir": p.is_dir(), "size": 0 if p.is_dir() else p.stat().st_size})
    rel = base.relative_to(settings.dev_workspace.resolve())
    return {"path": "" if str(rel) == "." else str(rel), "entries": entries}


@router.get("/file", dependencies=[require_permission(_PERM)])
async def read_file(path: str):
    target = _resolve(path)
    if not target.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a file")
    if target.stat().st_size > _TEXT_MAX:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File too large to edit")
    try:
        return {"path": path, "content": target.read_text()}
    except UnicodeDecodeError:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Binary file")


@router.post("/file")
async def write_file(
    body: WriteBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    target = _resolve(body.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body.content)
    await audit(db, "dev.edit", body.path, user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/test")
async def run_tests(user: Annotated[User, require_permission(_PERM)]):
    ws = settings.dev_workspace
    py = ws / "server" / ".venv" / "bin" / "python"
    python = str(py) if py.exists() else "python3"
    # Ensure deps + run pytest; a single shell keeps it one streamed job.
    cmd = ["bash", "-lc", f"cd {ws}/server && {python} -m pytest -q"]
    job = await jobs.start("Run tests", cmd, cwd=str(ws), kind="dev")
    return {"job_id": job.id}


@router.post("/build")
async def run_build(user: Annotated[User, require_permission(_PERM)]):
    ws = settings.dev_workspace
    cmd = ["bash", "-lc", f"cd {ws}/web && npm install --no-audit --no-fund --loglevel=error && npm run build"]
    job = await jobs.start("Build frontend", cmd, cwd=str(ws), kind="dev")
    return {"job_id": job.id}


@router.post("/install-deps")
async def install_deps(user: Annotated[User, require_permission(_PERM)]):
    ws = settings.dev_workspace
    cmd = [
        "bash", "-lc",
        f"cd {ws}/server && python3 -m venv .venv && .venv/bin/pip install -q -e '.[dev]'",
    ]
    job = await jobs.start("Install backend deps", cmd, cwd=str(ws), kind="dev")
    return {"job_id": job.id}


@router.post("/commit")
async def commit(
    body: CommitBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    ws = settings.dev_workspace
    if not (ws / ".git").exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Workspace not set up")
    await git(ws, "add", "-A")
    author = f"{user.display_name or user.username} (IntegratedOS)"
    code, out = await git(
        ws, "-c", f"user.name={author}", "-c", "user.email=integratedos@localhost",
        "commit", "-m", body.message,
    )
    if code != 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, out[-500:] or "commit failed")
    await audit(db, "dev.commit", body.message[:200], user=user, ip=client_ip(request))
    result: dict = {"committed": True, "output": out[-2000:]}
    if body.push:
        job = await jobs.start("git push", ["git", "push"], cwd=str(ws), kind="dev")
        await audit(db, "dev.push", user=user, ip=client_ip(request))
        result["push_job_id"] = job.id
    return result


@router.post("/push")
async def push(
    body: GitRefBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    ws = settings.dev_workspace
    args = ["git", "push"]
    if body.branch:
        args += ["-u", "origin", body.branch]
    await audit(db, "dev.push", body.branch or "current", user=user, ip=client_ip(request))
    job = await jobs.start("git push", args, cwd=str(ws), kind="dev")
    return {"job_id": job.id}


@router.get("/diff", dependencies=[require_permission(_PERM)])
async def diff():
    ws = settings.dev_workspace
    _, out = await git(ws, "diff", "--stat", "HEAD")
    _, full = await git(ws, "diff", "HEAD")
    return {"stat": out, "diff": full[:200_000]}


@router.get("/jobs", dependencies=[require_permission(_PERM)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("dev")]}


add_job_ws(router, "/jobs/{job_id}/ws", _PERM)


@router.websocket("/terminal/ws")
async def dev_terminal(websocket: WebSocket):
    """A PTY rooted in the workspace. mode=claude launches the Claude Code CLI."""
    import fcntl
    import struct
    import termios

    mode = websocket.query_params.get("mode", "shell")
    async with db_session() as db:
        user = await ws_current_user(websocket, db, _PERM)
        await audit(db, "dev.terminal", f"mode={mode}", user=user)
    await websocket.accept()

    ws_dir = settings.dev_workspace
    ws_dir.mkdir(parents=True, exist_ok=True)
    if mode == "claude":
        argv = [settings.claude_bin]
    else:
        argv = [os.environ.get("SHELL", "/bin/bash"), "-l"]

    master_fd, slave_fd = os.openpty()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=slave_fd, stdout=slave_fd, stderr=slave_fd,
            env={**os.environ, "TERM": "xterm-256color"},
            cwd=str(ws_dir), start_new_session=True,
        )
    except OSError as exc:
        await websocket.send_text(f"\r\nFailed to launch {argv[0]}: {exc}\r\n")
        await websocket.close()
        os.close(master_fd)
        os.close(slave_fd)
        return
    os.close(slave_fd)
    fcntl.ioctl(master_fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    def on_readable() -> None:
        try:
            data = os.read(master_fd, 65536)
        except OSError:
            data = b""
        if data:
            queue.put_nowait(data)
        else:
            loop.remove_reader(master_fd)
            queue.put_nowait(None)

    loop.add_reader(master_fd, on_readable)

    async def pump() -> None:
        while True:
            data = await queue.get()
            if data is None:
                break
            await websocket.send_text(data.decode("utf-8", errors="replace"))
        try:
            await websocket.close()
        except RuntimeError:
            pass

    out_task = asyncio.create_task(pump())
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "input":
                os.write(master_fd, msg.get("data", "").encode())
            elif msg.get("type") == "resize":
                rows = max(2, min(500, int(msg.get("rows", 24))))
                cols = max(2, min(1000, int(msg.get("cols", 80))))
                fcntl.ioctl(master_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        out_task.cancel()
        try:
            loop.remove_reader(master_fd)
        except (ValueError, OSError):
            pass
        if proc.returncode is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGHUP)
            except (ProcessLookupError, PermissionError):
                pass
        try:
            os.close(master_fd)
        except OSError:
            pass
