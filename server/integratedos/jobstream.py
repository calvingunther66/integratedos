"""Reusable WebSocket endpoint that streams a job's output.

Modules mount this via ``add_job_ws(router, "/jobs/{job_id}/ws", perm)``.
"""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .db import db_session
from .jobs import jobs
from .security.deps import ws_current_user


def add_job_ws(router: APIRouter, path: str, perm: str) -> None:
    @router.websocket(path)
    async def job_ws(websocket: WebSocket, job_id: str):
        async with db_session() as db:
            await ws_current_user(websocket, db, perm)
        job = jobs.get(job_id)
        if job is None:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        queue = await jobs.subscribe(job)
        try:
            while True:
                line = await queue.get()
                if line is None:
                    await websocket.send_json({"type": "end", "status": job.status, "exit_code": job.exit_code})
                    break
                await websocket.send_json({"type": "line", "data": line})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            jobs.unsubscribe(job, queue)
