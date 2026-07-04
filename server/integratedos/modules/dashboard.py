from __future__ import annotations

import asyncio
import platform
import socket

import psutil
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..db import db_session
from ..drivers import is_raspberry_pi
from ..drivers.system import snapshot, top_processes
from ..security.deps import require_permission, ws_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/info", dependencies=[require_permission("dashboard.view")])
async def info():
    return {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "is_raspberry_pi": is_raspberry_pi(),
        "cpu_count": psutil.cpu_count(),
    }


@router.get("/stats", dependencies=[require_permission("dashboard.view")])
async def stats():
    return snapshot()


@router.get("/processes", dependencies=[require_permission("dashboard.view")])
async def processes():
    return {"processes": top_processes()}


@router.websocket("/ws")
async def stats_ws(websocket: WebSocket):
    async with db_session() as db:
        await ws_current_user(websocket, db, "dashboard.view")
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(snapshot())
            await asyncio.sleep(2)
    except (WebSocketDisconnect, RuntimeError):
        pass
