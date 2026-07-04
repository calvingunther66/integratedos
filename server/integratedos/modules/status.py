"""Status Page (L): uptime monitors + a public status page.

Register monitors for HTTP endpoints, TCP ports, or systemd services; the Pi
checks them on a background loop, keeps a rolling history, and computes uptime.
A read-only **public** page (no login) at ``/api/status/page`` shows the current
state of monitors marked public — the classic self-hosted status page.
"""

from __future__ import annotations

import asyncio
import time
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status as httpstatus
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import db_session, get_db
from ..drivers.systemd import get_systemd_driver
from ..models import StatusCheck, StatusMonitor, User, utcnow
from ..modstate import is_enabled, require_module
from ..notify import notify
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/status", tags=["status"], dependencies=[require_module("status")])

_PERM = "status.manage"
KINDS = {"http", "tcp", "service"}
_MAX_CHECKS = 300
_UPTIME_WINDOW = 100  # checks used for the uptime %


class MonitorBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: str = "http"
    target: str = Field(min_length=1, max_length=256)
    interval_seconds: int = Field(default=60, ge=15, le=3600)
    enabled: bool = True
    public: bool = True


class UpdateBody(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    target: str | None = Field(default=None, max_length=256)
    interval_seconds: int | None = Field(default=None, ge=15, le=3600)
    enabled: bool | None = None
    public: bool | None = None


async def _probe(kind: str, target: str) -> tuple[bool, int | None, str]:
    """Return (ok, latency_ms, detail) for one monitor."""
    t0 = time.monotonic()
    try:
        if kind == "http":
            url = target if "://" in target else f"http://{target}"
            async with httpx.AsyncClient(timeout=8, follow_redirects=True) as c:
                r = await c.get(url)
            ms = int((time.monotonic() - t0) * 1000)
            return (r.status_code < 400, ms, f"HTTP {r.status_code}")
        if kind == "tcp":
            host, _, port = target.partition(":")
            fut = asyncio.open_connection(host, int(port or 80))
            reader, writer = await asyncio.wait_for(fut, timeout=8)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            ms = int((time.monotonic() - t0) * 1000)
            return (True, ms, "connected")
        if kind == "service":
            units = await get_systemd_driver().list_units({target})
            ms = int((time.monotonic() - t0) * 1000)
            active = units[0].active if units else "unknown"
            return (active == "active", ms, active)
    except Exception as exc:
        ms = int((time.monotonic() - t0) * 1000)
        return (False, ms, str(exc)[:120] or "error")
    return (False, None, "unknown kind")


async def _run_check(db: AsyncSession, monitor: StatusMonitor) -> None:
    ok, ms, detail = await _probe(monitor.kind, monitor.target)
    was_ok = monitor.last_ok
    db.add(StatusCheck(monitor_id=monitor.id, ok=ok, latency_ms=ms))
    monitor.last_ok = ok
    monitor.last_checked = utcnow()
    monitor.last_latency_ms = ms
    monitor.last_detail = detail
    # Notify on transitions (skip the very first check where was_ok is None).
    if was_ok is True and not ok:
        notify("status.down", f"{monitor.name} is DOWN ({detail})")
    elif was_ok is False and ok:
        notify("status.up", f"{monitor.name} recovered ({detail})")


async def _uptime_pct(db: AsyncSession, monitor_id: int) -> float | None:
    rows = (
        await db.scalars(
            select(StatusCheck.ok)
            .where(StatusCheck.monitor_id == monitor_id)
            .order_by(StatusCheck.ts.desc())
            .limit(_UPTIME_WINDOW)
        )
    ).all()
    if not rows:
        return None
    return round(100.0 * sum(1 for ok in rows if ok) / len(rows), 1)


async def _prune(db: AsyncSession, monitor_id: int) -> None:
    cutoff = await db.scalar(
        select(StatusCheck.id)
        .where(StatusCheck.monitor_id == monitor_id)
        .order_by(StatusCheck.id.desc())
        .offset(_MAX_CHECKS)
        .limit(1)
    )
    if cutoff is not None:
        await db.execute(delete(StatusCheck).where(StatusCheck.monitor_id == monitor_id, StatusCheck.id <= cutoff))


async def status_monitor() -> None:
    """Background checker; started from app lifespan."""
    while True:
        try:
            await asyncio.sleep(15)
            if not await is_enabled("status"):
                continue
            async with db_session() as db:
                monitors = (await db.scalars(select(StatusMonitor).where(StatusMonitor.enabled == True))).all()  # noqa: E712
                now = utcnow()
                for m in monitors:
                    due = m.last_checked is None or (now - m.last_checked).total_seconds() >= m.interval_seconds
                    if due:
                        await _run_check(db, m)
                        await _prune(db, m.id)
                await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            continue


async def _serialize(db: AsyncSession, m: StatusMonitor) -> dict:
    return {
        "id": m.id,
        "name": m.name,
        "kind": m.kind,
        "target": m.target,
        "interval_seconds": m.interval_seconds,
        "enabled": m.enabled,
        "public": m.public,
        "last_ok": m.last_ok,
        "last_checked": m.last_checked.isoformat() if m.last_checked else None,
        "last_latency_ms": m.last_latency_ms,
        "last_detail": m.last_detail,
        "uptime_pct": await _uptime_pct(db, m.id),
    }


@router.get("/monitors", dependencies=[require_permission(_PERM)])
async def list_monitors(db: Annotated[AsyncSession, Depends(get_db)]):
    monitors = (await db.scalars(select(StatusMonitor).order_by(StatusMonitor.id))).all()
    return {"monitors": [await _serialize(db, m) for m in monitors], "kinds": sorted(KINDS)}


@router.post("/monitors")
async def create_monitor(
    body: MonitorBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if body.kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(KINDS)}")
    m = StatusMonitor(
        name=body.name, kind=body.kind, target=body.target,
        interval_seconds=body.interval_seconds, enabled=body.enabled, public=body.public,
    )
    db.add(m)
    await db.flush()
    await _run_check(db, m)  # immediate first check
    await audit(db, "status.create", f"'{m.name}' {m.kind}:{m.target}", user=user, ip=client_ip(request), commit=False)
    await db.commit()
    return await _serialize(db, m)


@router.patch("/monitors/{monitor_id}")
async def update_monitor(
    monitor_id: int,
    body: UpdateBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    m = await db.get(StatusMonitor, monitor_id)
    if m is None:
        raise HTTPException(404, "Unknown monitor")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(m, key, value)
    await db.commit()
    return await _serialize(db, m)


@router.delete("/monitors/{monitor_id}")
async def delete_monitor(
    monitor_id: int,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    m = await db.get(StatusMonitor, monitor_id)
    if m is None:
        raise HTTPException(404, "Unknown monitor")
    await audit(db, "status.delete", f"'{m.name}'", user=user, ip=client_ip(request), commit=False)
    await db.delete(m)
    await db.commit()
    return {"ok": True}


@router.post("/monitors/{monitor_id}/check")
async def check_now(
    monitor_id: int,
    user: Annotated[User, require_permission(_PERM)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    m = await db.get(StatusMonitor, monitor_id)
    if m is None:
        raise HTTPException(404, "Unknown monitor")
    await _run_check(db, m)
    await _prune(db, m.id)
    await db.commit()
    return await _serialize(db, m)


# ---------------- PUBLIC (no auth) ----------------


@router.get("/public")
async def public_status(db: Annotated[AsyncSession, Depends(get_db)]):
    monitors = (
        await db.scalars(
            select(StatusMonitor).where(StatusMonitor.public == True).order_by(StatusMonitor.id)  # noqa: E712
        )
    ).all()
    items = []
    for m in monitors:
        items.append({
            "name": m.name,
            "ok": m.last_ok,
            "detail": m.last_detail,
            "uptime_pct": await _uptime_pct(db, m.id),
            "last_checked": m.last_checked.isoformat() if m.last_checked else None,
        })
    overall = "operational"
    if any(i["ok"] is False for i in items):
        overall = "degraded" if any(i["ok"] for i in items) else "down"
    elif not items:
        overall = "unknown"
    return {"overall": overall, "monitors": items, "generated_at": utcnow().isoformat()}


@router.get("/page", response_class=HTMLResponse)
async def public_page(db: Annotated[AsyncSession, Depends(get_db)]):
    data = await public_status(db)
    color = {"operational": "#0ca30c", "degraded": "#fab219", "down": "#d03b3b", "unknown": "#898781"}[data["overall"]]
    rows = ""
    for m in data["monitors"]:
        dot = "#0ca30c" if m["ok"] else ("#898781" if m["ok"] is None else "#d03b3b")
        up = f'{m["uptime_pct"]}%' if m["uptime_pct"] is not None else "—"
        state = "operational" if m["ok"] else ("pending" if m["ok"] is None else "down")
        rows += (
            f'<div class="m"><span class="d" style="background:{dot}"></span>'
            f'<span class="n">{_esc(m["name"])}</span>'
            f'<span class="u">{up} uptime</span>'
            f'<span class="s">{state}</span></div>'
        )
    if not data["monitors"]:
        rows = '<div class="empty">No public monitors configured.</div>'
    html = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Status · IntegratedOS</title><style>
  :root{{--page:#0d0d0d;--surface:#1a1a19;--border:rgba(255,255,255,.1);--ink:#fff;--ink2:#c3c2b7;--muted:#898781}}
  *{{box-sizing:border-box}}body{{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
  .wrap{{max-width:680px;margin:0 auto;padding:56px 20px}}
  .head{{display:flex;align-items:center;gap:12px;margin-bottom:8px}}
  .bd{{width:12px;height:12px;border-radius:50%;background:{color};box-shadow:0 0 10px {color}}}
  h1{{margin:0;font-size:22px}}
  .sub{{color:var(--muted);font-size:13px;margin:0 0 28px 24px;text-transform:capitalize}}
  .m{{display:flex;align-items:center;gap:12px;padding:14px 16px;background:var(--surface);border:1px solid var(--border);border-radius:10px;margin-bottom:8px}}
  .m .d{{width:9px;height:9px;border-radius:50%;flex:0 0 auto}}
  .m .n{{font-weight:600}}
  .m .u{{color:var(--muted);font-size:12px;margin-left:auto}}
  .m .s{{color:var(--ink2);font-size:12px;text-transform:capitalize;width:96px;text-align:right}}
  .empty{{color:var(--muted);text-align:center;padding:40px}}
  .foot{{color:var(--muted);font-size:11.5px;margin-top:24px;font-family:ui-monospace,Menlo,monospace}}
</style></head><body><div class="wrap">
  <div class="head"><span class="bd"></span><h1>IntegratedOS Status</h1></div>
  <p class="sub">{data["overall"]}</p>
  {rows}
  <div class="foot">generated {data["generated_at"]} · auto-refreshes every 60s</div>
</div><script>setTimeout(function(){{location.reload()}},60000)</script></body></html>"""
    return HTMLResponse(html)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
