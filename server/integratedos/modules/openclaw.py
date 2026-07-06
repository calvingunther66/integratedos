"""OpenClaw module: install and run the OpenClaw assistant on local Ollama.

OpenClaw (https://openclaw.ai) is a self-hosted personal AI assistant that
connects chat channels (WhatsApp, Telegram, Discord, …) to an AI model. This
module keeps it entirely optional: nothing is installed until an admin clicks
Install, which runs deploy/openclaw-setup.sh via sudo (Node 22+, the openclaw
npm package, and an ``openclaw.service`` unit that is created *disabled*).
The config is generated pre-wired to the on-device Ollama — no cloud API key
needed — and can be edited from the UI.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import get_db
from ..drivers.openclaw import get_openclaw_driver
from ..drivers.systemd import get_systemd_driver
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import User
from ..modstate import require_module
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/openclaw", tags=["openclaw"], dependencies=[require_module("openclaw")])

_USE = "openclaw.use"
_MANAGE = "openclaw.manage"

_MODEL_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}$")


def _config_path() -> Path:
    return settings.openclaw_config_dir / "openclaw.json"


def _read_config() -> dict | None:
    try:
        return json.loads(_config_path().read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _default_model_from_config() -> str:
    cfg = _read_config() or {}
    try:
        return cfg["agents"]["defaults"]["model"]["primary"]
    except (KeyError, TypeError):
        return ""


def _ollama_wired_config(model: str) -> dict:
    """A minimal openclaw.json pointed at the on-device Ollama.

    The native Ollama API URL is used on purpose — the /v1 OpenAI-compatible
    endpoint breaks tool calling in OpenClaw. ``apiKey`` names the env var the
    systemd unit sets (any non-empty value works for a local Ollama).
    """
    return {
        "models": {
            "providers": {
                "ollama": {
                    "baseUrl": settings.ollama_url,
                    "apiKey": "OLLAMA_API_KEY",
                    "api": "ollama",
                    "models": [{"id": model, "name": model, "input": ["text"]}],
                }
            }
        },
        "agents": {"defaults": {"model": {"primary": f"ollama/{model}"}}},
        "gateway": {"port": settings.openclaw_gateway_port},
    }


# ---------------- Status ----------------


@router.get("/status", dependencies=[require_permission(_USE)])
async def openclaw_status():
    drv = get_openclaw_driver()
    installed = drv.installed()
    node_version, node_ok = await drv.node_info()

    service = None
    if installed:
        units = await get_systemd_driver().list_units({"openclaw"})
        service = {
            "active": units[0].active,
            "sub": units[0].sub,
            "enabled": await drv.service_enabled(),
        }

    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{settings.ollama_url}/api/version")
            ollama_online = r.status_code == 200
    except httpx.HTTPError:
        ollama_online = False

    return {
        "installed": installed,
        "version": await drv.version() if installed else None,
        "node": {"version": node_version, "supported": node_ok},
        "service": service,
        "gateway_online": await drv.gateway_online() if installed else False,
        "gateway_port": settings.openclaw_gateway_port,
        "config_exists": _config_path().is_file(),
        "config_path": str(_config_path()),
        "default_model": _default_model_from_config(),
        "ollama": {"online": ollama_online, "url": settings.ollama_url},
    }


@router.get("/models", dependencies=[require_permission(_USE)])
async def ollama_models():
    """Installed Ollama models, for the default-model picker."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{settings.ollama_url}/api/tags")
            r.raise_for_status()
            data = r.json()
    except (httpx.HTTPError, json.JSONDecodeError):
        return {"online": False, "models": []}
    return {
        "online": True,
        "models": [
            {
                "name": m["name"],
                "size": m.get("size", 0),
                "parameter_size": (m.get("details") or {}).get("parameter_size", ""),
            }
            for m in data.get("models", [])
        ],
    }


# ---------------- Install / update / uninstall (streamed jobs) ----------------


@router.post("/install")
async def install(
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_openclaw_driver()
    await audit(db, "openclaw.install", user=user, ip=client_ip(request))
    job = await jobs.start(
        "openclaw install", drv.install_command(settings.openclaw_gateway_port), kind="openclaw"
    )
    return {"job_id": job.id}


@router.post("/update")
async def update(
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_openclaw_driver()
    if not drv.installed():
        raise HTTPException(status.HTTP_409_CONFLICT, "OpenClaw is not installed")
    await audit(db, "openclaw.update", user=user, ip=client_ip(request))
    job = await jobs.start("openclaw update", drv.update_command(), kind="openclaw")
    return {"job_id": job.id}


@router.post("/uninstall")
async def uninstall(
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_openclaw_driver()
    if not drv.installed():
        raise HTTPException(status.HTTP_409_CONFLICT, "OpenClaw is not installed")
    await audit(db, "openclaw.uninstall", user=user, ip=client_ip(request))
    job = await jobs.start("openclaw uninstall", drv.uninstall_command(), kind="openclaw")
    return {"job_id": job.id}


# ---------------- Config ----------------


class ConfigBody(BaseModel):
    content: str = Field(max_length=256 * 1024)


class GenerateBody(BaseModel):
    model: str = Field(min_length=1, max_length=128)


@router.get("/config", dependencies=[require_permission(_MANAGE)])
async def get_config():
    path = _config_path()
    try:
        content = path.read_text()
    except OSError:
        content = ""
    return {"path": str(path), "exists": path.is_file(), "content": content}


@router.put("/config")
async def put_config(
    body: ConfigBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    try:
        json.loads(body.content)
    except json.JSONDecodeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Config must be valid JSON: {exc}")
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.content)
    await audit(db, "openclaw.config_saved", user=user, ip=client_ip(request))
    return {"ok": True, "restart_needed": True}


@router.post("/config/generate")
async def generate_config(
    body: GenerateBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not _MODEL_RE.match(body.model):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid model name")
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        path.replace(path.with_suffix(".json.bak"))
    path.write_text(json.dumps(_ollama_wired_config(body.model), indent=2) + "\n")
    await audit(db, "openclaw.config_generated", f"model=ollama/{body.model}", user=user, ip=client_ip(request))
    return {"ok": True, "path": str(path), "default_model": f"ollama/{body.model}"}


# ---------------- Service control & logs ----------------


@router.post("/service/{action}")
async def service_action(
    action: str,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    drv = get_openclaw_driver()
    if not drv.installed():
        raise HTTPException(status.HTTP_409_CONFLICT, "OpenClaw is not installed")
    if action in {"start", "stop", "restart"}:
        code, out = await get_systemd_driver().control(action, "openclaw")
    elif action in {"enable", "disable"}:
        code, out = await drv.set_enabled(action == "enable")
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown action")
    if code != 0:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, out.strip()[:300] or f"{action} failed")
    await audit(db, f"openclaw.service_{action}", user=user, ip=client_ip(request))
    return {"ok": True, "output": out[-2000:]}


@router.get("/logs", dependencies=[require_permission(_USE)])
async def logs(lines: int = 200):
    lines = max(10, min(lines, 1000))
    out = await get_systemd_driver().logs("openclaw", lines)
    return {"logs": out[-64 * 1024 :]}


@router.get("/jobs", dependencies=[require_permission(_USE)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("openclaw")]}


add_job_ws(router, "/jobs/{job_id}/ws", _USE)
