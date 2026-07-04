from __future__ import annotations

import asyncio
import fcntl
import json
import os
import pwd
import signal
import struct
import termios

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..audit import audit
from ..config import settings
from ..db import db_session
from ..security.deps import ws_current_user

router = APIRouter(prefix="/api/terminal", tags=["terminal"])


def _default_shell() -> str:
    if settings.terminal_shell:
        return settings.terminal_shell
    try:
        return pwd.getpwuid(os.getuid()).pw_shell or "/bin/bash"
    except KeyError:
        return "/bin/bash"


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


@router.websocket("/ws")
async def terminal_ws(websocket: WebSocket):
    from ..modstate import is_enabled

    if not await is_enabled("terminal"):
        await websocket.close(code=4409)
        return
    async with db_session() as db:
        user = await ws_current_user(websocket, db, "terminal.use")
        await audit(db, "terminal.open", user=user)
    await websocket.accept()

    master_fd, slave_fd = os.openpty()
    shell = _default_shell()
    env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
    proc = await asyncio.create_subprocess_exec(
        shell,
        "-l",
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        env=env,
        start_new_session=True,
        cwd=os.path.expanduser("~"),
    )
    os.close(slave_fd)
    _set_winsize(master_fd, 24, 80)

    loop = asyncio.get_running_loop()
    out_queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    def on_readable() -> None:
        try:
            data = os.read(master_fd, 65536)
        except OSError:
            data = b""
        if data:
            out_queue.put_nowait(data)
        else:
            loop.remove_reader(master_fd)
            out_queue.put_nowait(None)

    loop.add_reader(master_fd, on_readable)

    async def pump_output() -> None:
        while True:
            data = await out_queue.get()
            if data is None:
                break
            await websocket.send_text(data.decode("utf-8", errors="replace"))
        try:
            await websocket.close()
        except RuntimeError:
            pass

    output_task = asyncio.create_task(pump_output())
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
                _set_winsize(master_fd, rows, cols)
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        output_task.cancel()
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
        async with db_session() as db:
            await audit(db, "terminal.close", user=user)
