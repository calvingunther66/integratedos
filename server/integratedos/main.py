from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .bootstrap import ensure_dirs, seed_roles
from .db import db_session, init_db
from .drivers import system as system_driver
from .modstate import seed_modules
from .modules import (
    admin,
    ai,
    apps,
    auth,
    automations,
    backup,
    containers,
    dashboard,
    dev,
    files,
    games,
    gpio,
    network,
    openclaw,
    power,
    sensors,
    status,
    tasks,
    terminal,
    tracker,
    update,
    vault,
)
from .scheduler import start_scheduler, stop_scheduler

log = logging.getLogger("integratedos")

# web/dist next to the repo root (server/../web/dist), overridable for packaging.
WEB_DIST = Path(__file__).resolve().parent.parent.parent / "web" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    await init_db()
    async with db_session() as db:
        await seed_roles(db)
        await seed_modules(db)
    await gpio.restore_pins()
    # First cpu_percent() call always reads 0.0 — prime the counters off-loop.
    await asyncio.to_thread(system_driver.prime)
    await start_scheduler()
    await backup.init_backup_schedule()
    await automations.init_automation_schedules()
    await vault.init_vault_schedule()
    presence_task = asyncio.create_task(tracker.presence_monitor())
    tracker.init_findmy_schedule()
    automation_task = asyncio.create_task(automations.automation_monitor())
    sensor_task = asyncio.create_task(sensors.sensor_monitor())
    status_task = asyncio.create_task(status.status_monitor())
    log.info("IntegratedOS %s started", __version__)
    yield
    presence_task.cancel()
    automation_task.cancel()
    sensor_task.cancel()
    status_task.cancel()
    stop_scheduler()


def create_app() -> FastAPI:
    app = FastAPI(title="IntegratedOS", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)

    # The serif fonts + React bundle over the tunnel are the whole first paint;
    # make sure they leave the Pi compressed even if cloudflared doesn't do it.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    for module in (auth, dashboard, files, terminal, ai, openclaw, apps, dev, power, gpio, tasks, network, tracker, games, automations, sensors, status, vault, containers, backup, update, admin):
        app.include_router(module.router)

    @app.get("/api/health")
    async def health():
        return {"ok": True, "version": __version__}

    if WEB_DIST.is_dir():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = (WEB_DIST / full_path).resolve()
            if full_path and candidate.is_relative_to(WEB_DIST) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(WEB_DIST / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        async def no_frontend():
            return JSONResponse(
                {"detail": "Frontend not built. Run: cd web && npm install && npm run build"},
                status_code=503,
            )

    return app


app = create_app()
