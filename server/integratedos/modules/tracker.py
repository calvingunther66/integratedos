"""Device Tracker: watch Bluetooth devices (like a Flipper Zero) AirTag-style.

Register a device by MAC (or generate one), and the Pi's BLE scanner reports
whether it's in range, its signal strength / approximate distance, and when it
was last seen. Presence transitions (arrive / leave) can fire notifications.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import db_session, get_db
from ..drivers.ble import (
    MockBleScanner,
    generate_mac,
    get_ble_scanner,
    normalize_mac,
    proximity_band,
    rssi_to_distance,
)
from ..models import TrackedDevice, User, utcnow
from ..modstate import require_module
from ..notify import notify
from ..security.deps import client_ip, require_permission, ws_current_user

router = APIRouter(prefix="/api/tracker", tags=["tracker"], dependencies=[require_module("tracker")])

_PERM = "tracker.use"
# A device is "present" if seen within this many seconds.
PRESENCE_WINDOW = 45
_MAC_RE_KINDS = {"flipper", "phone", "tag", "generic"}


class DeviceBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    mac: str = Field(max_length=17)
    kind: str = Field(default="generic")
    notify_arrive: bool = False
    notify_leave: bool = True


class DevicePatch(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    notify_arrive: bool | None = None
    notify_leave: bool | None = None


def _valid_mac(mac: str) -> bool:
    parts = mac.split(":")
    return len(parts) == 6 and all(len(p) == 2 and _is_hex(p) for p in parts)


def _is_hex(s: str) -> bool:
    try:
        int(s, 16)
        return True
    except ValueError:
        return False


async def _sync_mock_visibility(db: AsyncSession) -> None:
    """In dev, make every registered device visible to the mock scanner."""
    scanner = get_ble_scanner()
    if isinstance(scanner, MockBleScanner):
        rows = (await db.scalars(select(TrackedDevice))).all()
        scanner.mock_set_visible({d.mac: d.name for d in rows})


def _device_status(dev: TrackedDevice, obs_map: dict) -> dict:
    obs = obs_map.get(dev.mac)
    now = time.time()
    present = obs is not None and (now - obs.last_seen) < PRESENCE_WINDOW
    payload = {
        "id": dev.id,
        "name": dev.name,
        "mac": dev.mac,
        "kind": dev.kind,
        "notify_arrive": dev.notify_arrive,
        "notify_leave": dev.notify_leave,
        "present": present,
        "rssi": obs.rssi if obs else None,
        "distance_m": rssi_to_distance(obs.rssi) if obs else None,
        "proximity": proximity_band(obs.rssi) if obs else None,
        "last_seen": (
            datetime.fromtimestamp(obs.last_seen, tz=timezone.utc).isoformat()
            if obs
            else (dev.last_seen.isoformat() if dev.last_seen else None)
        ),
    }
    return payload


@router.get("/status", dependencies=[require_permission(_PERM)])
async def tracker_status():
    scanner = get_ble_scanner()
    await scanner.ensure_started()
    return {
        "available": scanner.available(),
        "mock": isinstance(scanner, MockBleScanner),
        "presence_window_seconds": PRESENCE_WINDOW,
    }


@router.get("/generate-mac", dependencies=[require_permission(_PERM)])
async def new_mac():
    return {"mac": generate_mac()}


@router.get("/scan", dependencies=[require_permission(_PERM)])
async def scan_nearby(db: Annotated[AsyncSession, Depends(get_db)]):
    """All BLE devices currently in range, for picking one to track."""
    scanner = get_ble_scanner()
    await scanner.ensure_started()
    await _sync_mock_visibility(db)
    known = {d.mac for d in (await db.scalars(select(TrackedDevice))).all()}
    out = []
    for mac, obs in sorted(scanner.observations().items(), key=lambda kv: kv[1].rssi, reverse=True):
        out.append(
            {
                "mac": mac,
                "name": obs.name or "(unknown)",
                "rssi": obs.rssi,
                "distance_m": rssi_to_distance(obs.rssi),
                "proximity": proximity_band(obs.rssi),
                "tracked": mac in known,
            }
        )
    return {"devices": out}


@router.get("/devices", dependencies=[require_permission(_PERM)])
async def list_devices(db: Annotated[AsyncSession, Depends(get_db)]):
    scanner = get_ble_scanner()
    await scanner.ensure_started()
    await _sync_mock_visibility(db)
    obs = scanner.observations()
    rows = (await db.scalars(select(TrackedDevice).order_by(TrackedDevice.name))).all()
    return {"devices": [_device_status(d, obs) for d in rows]}


@router.post("/devices")
async def add_device(
    body: DeviceBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    mac = normalize_mac(body.mac)
    if not _valid_mac(mac):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid MAC address (aa:bb:cc:dd:ee:ff)")
    kind = body.kind if body.kind in _MAC_RE_KINDS else "generic"
    if await db.scalar(select(TrackedDevice).where(TrackedDevice.mac == mac)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That MAC is already tracked")
    dev = TrackedDevice(
        name=body.name, mac=mac, kind=kind,
        notify_arrive=body.notify_arrive, notify_leave=body.notify_leave,
    )
    db.add(dev)
    await db.commit()
    await audit(db, "tracker.device_added", f"{body.name} {mac} ({kind})", user=user, ip=client_ip(request))
    return {"id": dev.id, "name": dev.name, "mac": dev.mac, "kind": dev.kind}


@router.patch("/devices/{device_id}")
async def update_device(
    device_id: int,
    body: DevicePatch,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    dev = await db.get(TrackedDevice, device_id)
    if dev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    if body.name is not None:
        dev.name = body.name
    if body.notify_arrive is not None:
        dev.notify_arrive = body.notify_arrive
    if body.notify_leave is not None:
        dev.notify_leave = body.notify_leave
    await db.commit()
    await audit(db, "tracker.device_updated", dev.name, user=user, ip=client_ip(request))
    return {"ok": True}


@router.delete("/devices/{device_id}")
async def delete_device(
    device_id: int,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    dev = await db.get(TrackedDevice, device_id)
    if dev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    name = dev.name
    await db.delete(dev)
    await db.commit()
    await audit(db, "tracker.device_deleted", name, user=user, ip=client_ip(request))
    return {"ok": True}


@router.websocket("/ws")
async def tracker_ws(websocket: WebSocket):
    from ..modstate import is_enabled

    if not await is_enabled("tracker"):
        await websocket.close(code=4409)
        return
    async with db_session() as db:
        await ws_current_user(websocket, db, _PERM)
    await websocket.accept()
    scanner = get_ble_scanner()
    await scanner.ensure_started()
    try:
        while True:
            async with db_session() as db:
                await _sync_mock_visibility(db)
                obs = scanner.observations()
                rows = (await db.scalars(select(TrackedDevice).order_by(TrackedDevice.name))).all()
                payload = [_device_status(d, obs) for d in rows]
            await websocket.send_json({"devices": payload})
            await asyncio.sleep(2)
    except (WebSocketDisconnect, RuntimeError):
        pass


async def presence_monitor() -> None:
    """Background loop: detect arrive/leave transitions and notify. Runs forever."""
    scanner = get_ble_scanner()
    await scanner.ensure_started()
    while True:
        try:
            await asyncio.sleep(10)
            async with db_session() as db:
                await _sync_mock_visibility(db)
                obs = scanner.observations()
                now = time.time()
                rows = (await db.scalars(select(TrackedDevice))).all()
                changed = False
                for dev in rows:
                    o = obs.get(dev.mac)
                    present = o is not None and (now - o.last_seen) < PRESENCE_WINDOW
                    if present and o is not None:
                        dev.last_seen = utcnow()
                    if present != dev.last_present:
                        if present and dev.notify_arrive:
                            notify("tracker.arrived", f"{dev.name} came in range")
                        elif not present and dev.notify_leave:
                            notify("tracker.left", f"{dev.name} left range")
                        dev.last_present = present
                        changed = True
                    elif present:
                        changed = True  # persist last_seen bump
                if changed:
                    await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(10)
