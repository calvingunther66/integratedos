"""Game Servers: host Minecraft (Java and/or Bedrock) servers in Docker.

Each server is a GameServer row + a docker-compose project rendered by the
Minecraft driver. You can run several at once (Java and Bedrock, different
ports). Lifecycle actions (up/down/restart/pull) run as streaming jobs; a
built-in console lets you send in-game commands over RCON.
"""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..drivers.minecraft import (
    BEDROCK_INTERNAL_PORT,
    JAVA_INTERNAL_PORT,
    MockMinecraftDriver,
    get_minecraft_driver,
)
from ..jobs import jobs
from ..jobstream import add_job_ws
from ..models import GameServer, User
from ..modstate import require_module
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/games", tags=["games"], dependencies=[require_module("games")])

_USE = "games.use"
_MANAGE = "games.manage"

_EDITIONS = {"java", "bedrock"}
_TYPES = {"VANILLA", "PAPER", "FABRIC", "FORGE", "SPIGOT", "PURPUR"}
_DIFFICULTIES = {"peaceful", "easy", "normal", "hard"}
_GAMEMODES = {"survival", "creative", "adventure", "spectator"}


class CreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9 _-]+$")
    edition: str = "java"
    server_type: str = "VANILLA"
    version: str = Field(default="LATEST", max_length=24)
    port: int | None = Field(default=None, ge=1024, le=65535)
    memory_mb: int = Field(default=2048, ge=512, le=32768)
    motd: str = Field(default="An IntegratedOS Minecraft server", max_length=128)
    difficulty: str = "normal"
    gamemode: str = "survival"
    max_players: int = Field(default=10, ge=1, le=200)
    autostart: bool = True


class UpdateBody(BaseModel):
    version: str | None = Field(default=None, max_length=24)
    server_type: str | None = None
    memory_mb: int | None = Field(default=None, ge=512, le=32768)
    motd: str | None = Field(default=None, max_length=128)
    difficulty: str | None = None
    gamemode: str | None = None
    max_players: int | None = Field(default=None, ge=1, le=200)
    autostart: bool | None = None


class ActionBody(BaseModel):
    action: str = Field(pattern="^(up|down|restart|pull)$")


class ConsoleBody(BaseModel):
    command: str = Field(min_length=1, max_length=512)


def _validate_choices(edition: str, server_type: str, difficulty: str, gamemode: str) -> None:
    if edition not in _EDITIONS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "edition must be 'java' or 'bedrock'")
    if server_type.upper() not in _TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"server_type must be one of {sorted(_TYPES)}")
    if difficulty not in _DIFFICULTIES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"difficulty must be one of {sorted(_DIFFICULTIES)}")
    if gamemode not in _GAMEMODES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"gamemode must be one of {sorted(_GAMEMODES)}")


def _serialize(server: GameServer, state) -> dict:
    """Public representation — never leaks the RCON password."""
    internal = BEDROCK_INTERNAL_PORT if server.edition == "bedrock" else JAVA_INTERNAL_PORT
    return {
        "id": server.id,
        "name": server.name,
        "edition": server.edition,
        "server_type": server.server_type,
        "version": server.version,
        "port": server.port,
        "internal_port": internal,
        "protocol": "udp" if server.edition == "bedrock" else "tcp",
        "memory_mb": server.memory_mb,
        "motd": server.motd,
        "difficulty": server.difficulty,
        "gamemode": server.gamemode,
        "max_players": server.max_players,
        "autostart": server.autostart,
        "created_at": server.created_at.isoformat(),
        "running": state.running,
        "status": state.status,
        "installed": True,
    }


async def _get(db: AsyncSession, server_id: int) -> GameServer:
    server = await db.get(GameServer, server_id)
    if server is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown game server")
    return server


@router.get("/status", dependencies=[require_permission(_USE)])
async def status_(db: Annotated[AsyncSession, Depends(get_db)]):
    drv = get_minecraft_driver()
    first_id = await db.scalar(select(GameServer.id).limit(1))
    return {
        "docker_available": drv.available(),
        "mock": isinstance(drv, MockMinecraftDriver),
        "has_servers": first_id is not None,
    }


@router.get("", dependencies=[require_permission(_USE)])
async def list_servers(db: Annotated[AsyncSession, Depends(get_db)]):
    drv = get_minecraft_driver()
    servers = (await db.scalars(select(GameServer).order_by(GameServer.id))).all()
    out = []
    for s in servers:
        state = await drv.state(s.id)
        out.append(_serialize(s, state))
    return {"servers": out}


@router.post("")
async def create_server(
    body: CreateBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _validate_choices(body.edition, body.server_type, body.difficulty, body.gamemode)

    # Name uniqueness.
    if await db.scalar(select(GameServer).where(GameServer.name == body.name)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A server with that name already exists")

    port = body.port or (BEDROCK_INTERNAL_PORT if body.edition == "bedrock" else JAVA_INTERNAL_PORT)
    if await db.scalar(select(GameServer).where(GameServer.port == port)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Port {port} is already used by another server")

    server = GameServer(
        name=body.name,
        edition=body.edition,
        server_type=body.server_type.upper(),
        version=body.version or "LATEST",
        port=port,
        memory_mb=body.memory_mb,
        motd=body.motd,
        difficulty=body.difficulty,
        gamemode=body.gamemode,
        max_players=body.max_players,
        autostart=body.autostart,
        rcon_password=secrets.token_hex(16),
    )
    db.add(server)
    await db.flush()  # assign id before rendering the compose file

    drv = get_minecraft_driver()
    drv.write_compose(server)
    await audit(db, "games.create", f"{server.edition} '{server.name}' :{port}", user=user, ip=client_ip(request), commit=False)
    await db.commit()

    state = await drv.state(server.id)
    return _serialize(server, state)


@router.patch("/{server_id}")
async def update_server(
    server_id: int,
    body: UpdateBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    server = await _get(db, server_id)
    data = body.model_dump(exclude_unset=True)
    if "server_type" in data and data["server_type"]:
        if data["server_type"].upper() not in _TYPES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"server_type must be one of {sorted(_TYPES)}")
        data["server_type"] = data["server_type"].upper()
    if "difficulty" in data and data["difficulty"] not in _DIFFICULTIES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"difficulty must be one of {sorted(_DIFFICULTIES)}")
    if "gamemode" in data and data["gamemode"] not in _GAMEMODES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"gamemode must be one of {sorted(_GAMEMODES)}")

    for key, value in data.items():
        setattr(server, key, value)

    drv = get_minecraft_driver()
    drv.write_compose(server)
    await audit(db, "games.update", f"'{server.name}'", user=user, ip=client_ip(request), commit=False)
    await db.commit()
    state = await drv.state(server.id)
    return _serialize(server, state)


@router.post("/{server_id}/action")
async def server_action(
    server_id: int,
    body: ActionBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    server = await _get(db, server_id)
    drv = get_minecraft_driver()
    await audit(db, "games.action", f"{body.action} '{server.name}'", user=user, ip=client_ip(request))

    if isinstance(drv, MockMinecraftDriver):
        await drv.run_mock_action(server.id, body.action)
        job = await jobs.start(f"{body.action} {server.name}", ["echo", f"[mock] {body.action} {server.name}"], kind="games")
    else:
        job = await jobs.start(
            f"{body.action} {server.name}",
            drv.compose_command_for_job(body.action),
            cwd=str(drv.project_dir(server.id)),
            kind="games",
        )
    return {"job_id": job.id}


@router.delete("/{server_id}")
async def delete_server(
    server_id: int,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    server = await _get(db, server_id)
    drv = get_minecraft_driver()
    await drv.destroy(server.id)
    await audit(db, "games.delete", f"'{server.name}'", user=user, ip=client_ip(request), commit=False)
    await db.delete(server)
    await db.commit()
    return {"ok": True}


@router.get("/{server_id}/logs", dependencies=[require_permission(_USE)])
async def server_logs(server_id: int, db: Annotated[AsyncSession, Depends(get_db)], tail: int = 200):
    await _get(db, server_id)
    drv = get_minecraft_driver()
    return {"logs": await drv.logs(server_id, min(tail, 2000))}


@router.post("/{server_id}/console")
async def server_console(
    server_id: int,
    body: ConsoleBody,
    user: Annotated[User, require_permission(_USE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    server = await _get(db, server_id)
    drv = get_minecraft_driver()
    if not isinstance(drv, MockMinecraftDriver):
        state = await drv.state(server.id)
        if not state.running:
            raise HTTPException(status.HTTP_409_CONFLICT, "Server is not running")
    await audit(db, "games.console", f"'{server.name}': {body.command}", user=user, ip=client_ip(request))
    output = await drv.console(server, body.command)
    return {"output": output}


@router.get("/jobs", dependencies=[require_permission(_USE)])
async def list_jobs():
    return {"jobs": [j.snapshot() for j in jobs.list("games")]}


add_job_ws(router, "/jobs/{job_id}/ws", _USE)
