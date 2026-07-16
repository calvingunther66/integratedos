from __future__ import annotations

import asyncio
import platform
import socket
from typing import AsyncIterator

import psutil
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..db import db_session
from ..drivers import is_raspberry_pi
from ..drivers.system import snapshot, top_processes
from ..security.deps import require_permission, ws_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


class _StatsBroadcaster:
    """One shared psutil sampler fanned out to every dashboard WS client.

    snapshot() and top_processes() are blocking psutil sweeps. They used to run
    inline in each client's async loop, so every open dashboard tab periodically
    froze the event loop that also serves the terminal WS and all API calls.
    Now a single background task samples in a worker thread (only while at
    least one client is connected) and all clients await the shared result.
    """

    INTERVAL = 2.0
    PROC_EVERY = 5  # refresh top processes every 5th tick (~10s)

    def __init__(self) -> None:
        self.latest: dict | None = None
        self.procs: list[dict] = []
        self._cond = asyncio.Condition()
        self._task: asyncio.Task | None = None
        self._subscribers = 0

    async def _run(self) -> None:
        tick = 0
        while True:
            data = await asyncio.to_thread(snapshot)
            if tick % self.PROC_EVERY == 0:
                self.procs = await asyncio.to_thread(top_processes)
                data["processes"] = self.procs
            tick += 1
            async with self._cond:
                self.latest = data
                self._cond.notify_all()
            await asyncio.sleep(self.INTERVAL)

    async def subscribe(self) -> None:
        async with self._cond:
            self._subscribers += 1
            if self._task is None or self._task.done():
                self._task = asyncio.create_task(self._run())

    async def unsubscribe(self) -> None:
        async with self._cond:
            self._subscribers -= 1
            if self._subscribers <= 0 and self._task is not None:
                self._task.cancel()
                self._task = None
                self.latest = None

    async def stream(self) -> AsyncIterator[dict]:
        """Yield each new snapshot; the first one always carries processes so a
        newly connected client doesn't wait up to 10s for its table."""
        first = True
        last: dict | None = None
        while True:
            async with self._cond:
                while self.latest is None or self.latest is last:
                    await self._cond.wait()
                last = self.latest
            if first and "processes" not in last:
                first = False
                yield {**last, "processes": self.procs}
                continue
            first = False
            yield last


_broadcaster = _StatsBroadcaster()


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
    if _broadcaster.latest is not None:
        return _broadcaster.latest
    return await asyncio.to_thread(snapshot)


@router.get("/processes", dependencies=[require_permission("dashboard.view")])
async def processes():
    return {"processes": await asyncio.to_thread(top_processes)}


@router.websocket("/ws")
async def stats_ws(websocket: WebSocket):
    async with db_session() as db:
        await ws_current_user(websocket, db, "dashboard.view")
    await websocket.accept()
    await _broadcaster.subscribe()
    try:
        async for data in _broadcaster.stream():
            await websocket.send_json(data)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await _broadcaster.unsubscribe()
