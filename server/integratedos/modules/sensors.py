"""Sensors (K): I²C / 1-Wire / SoC sensor dashboards with history.

Register a sensor (a DS18B20 on the 1-Wire bus, the SoC temperature, a BME280
channel, …) and the Pi samples it on a background loop, keeping a rolling
history you can chart. Off a Pi a mock driver produces smooth synthetic traces
so the whole dashboard works with no hardware.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import db_session, get_db
from ..drivers.sensors import SENSOR_KINDS, MockSensorDriver, get_sensor_driver
from ..models import Sensor, SensorReading, User, utcnow
from ..modstate import is_enabled, require_module
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/sensors", tags=["sensors"], dependencies=[require_module("sensors")])

_USE = "sensors.use"
_MANAGE = "sensors.manage"
_HISTORY = 120  # readings returned/retained per sensor
_MAX_READINGS = 500


class AddBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: str
    address: str = Field(default="", max_length=64)
    channel: str = Field(default="", max_length=24)
    unit: str | None = Field(default=None, max_length=12)


class UpdateBody(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None


async def _history(db: AsyncSession, sensor_id: int, limit: int = _HISTORY) -> list[dict]:
    rows = (
        await db.scalars(
            select(SensorReading)
            .where(SensorReading.sensor_id == sensor_id)
            .order_by(SensorReading.ts.desc())
            .limit(limit)
        )
    ).all()
    return [{"ts": r.ts.isoformat(), "value": r.value} for r in reversed(rows)]


def _serialize(s: Sensor, history: list[dict]) -> dict:
    return {
        "id": s.id,
        "name": s.name,
        "kind": s.kind,
        "address": s.address,
        "channel": s.channel,
        "unit": s.unit,
        "enabled": s.enabled,
        "last_value": s.last_value,
        "last_read": s.last_read.isoformat() if s.last_read else None,
        "history": history,
    }


async def _sample_once() -> None:
    drv = get_sensor_driver()
    async with db_session() as db:
        sensors = (await db.scalars(select(Sensor).where(Sensor.enabled == True))).all()  # noqa: E712
        now = utcnow()
        for s in sensors:
            value = drv.read(s.kind, s.address, s.channel)
            if value is None:
                continue
            db.add(SensorReading(sensor_id=s.id, value=value, ts=now))
            s.last_value = value
            s.last_read = now
        await db.commit()
        # Prune history beyond the cap, per sensor.
        for s in sensors:
            count = await db.scalar(
                select(SensorReading.id).where(SensorReading.sensor_id == s.id).order_by(SensorReading.id.desc()).offset(_MAX_READINGS).limit(1)
            )
            if count is not None:
                await db.execute(
                    delete(SensorReading).where(SensorReading.sensor_id == s.id, SensorReading.id <= count)
                )
        await db.commit()


async def sensor_monitor() -> None:
    """Background sampler; started from app lifespan."""
    while True:
        try:
            await asyncio.sleep(max(5, settings.sensor_poll_seconds))
            if not await is_enabled("sensors"):
                continue
            await _sample_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            continue


@router.get("/status", dependencies=[require_permission(_USE)])
async def sensor_status():
    drv = get_sensor_driver()
    return {
        "available": drv.available(),
        "mock": isinstance(drv, MockSensorDriver),
        "poll_seconds": settings.sensor_poll_seconds,
        "kinds": {k: {"label": v["label"], "channels": v["channels"], "needs_address": v["needs_address"]} for k, v in SENSOR_KINDS.items()},
    }


@router.get("/discover", dependencies=[require_permission(_MANAGE)])
async def discover():
    drv = get_sensor_driver()
    return {"found": [{"kind": d.kind, "address": d.address, "label": d.label} for d in drv.discover()]}


@router.get("", dependencies=[require_permission(_USE)])
async def list_sensors(db: Annotated[AsyncSession, Depends(get_db)]):
    sensors = (await db.scalars(select(Sensor).order_by(Sensor.id))).all()
    out = []
    for s in sensors:
        out.append(_serialize(s, await _history(db, s.id)))
    return {"sensors": out}


@router.post("")
async def add_sensor(
    body: AddBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    kind_spec = SENSOR_KINDS.get(body.kind)
    if kind_spec is None:
        raise HTTPException(400, f"Unknown sensor kind '{body.kind}'")
    channels = kind_spec["channels"]
    channel = body.channel or next(iter(channels))
    if channel not in channels:
        raise HTTPException(400, f"channel must be one of {sorted(channels)}")
    if kind_spec["needs_address"] and not body.address:
        raise HTTPException(400, f"{body.kind} requires an address")
    unit = body.unit if body.unit is not None else channels[channel]

    sensor = Sensor(
        name=body.name, kind=body.kind, address=body.address, channel=channel, unit=unit
    )
    db.add(sensor)
    await db.flush()
    await audit(db, "sensors.add", f"'{sensor.name}' {sensor.kind}/{sensor.channel}", user=user, ip=client_ip(request), commit=False)
    await db.commit()
    return _serialize(sensor, [])


@router.patch("/{sensor_id}")
async def update_sensor(
    sensor_id: int,
    body: UpdateBody,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    sensor = await db.get(Sensor, sensor_id)
    if sensor is None:
        raise HTTPException(404, "Unknown sensor")
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        sensor.name = data["name"]
    if "enabled" in data:
        sensor.enabled = data["enabled"]
    await db.commit()
    return _serialize(sensor, await _history(db, sensor_id))


@router.delete("/{sensor_id}")
async def delete_sensor(
    sensor_id: int,
    user: Annotated[User, require_permission(_MANAGE)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    sensor = await db.get(Sensor, sensor_id)
    if sensor is None:
        raise HTTPException(404, "Unknown sensor")
    await audit(db, "sensors.delete", f"'{sensor.name}'", user=user, ip=client_ip(request), commit=False)
    await db.delete(sensor)
    await db.commit()
    return {"ok": True}


@router.get("/{sensor_id}/history", dependencies=[require_permission(_USE)])
async def sensor_history(sensor_id: int, db: Annotated[AsyncSession, Depends(get_db)], limit: int = _HISTORY):
    if await db.get(Sensor, sensor_id) is None:
        raise HTTPException(404, "Unknown sensor")
    return {"history": await _history(db, sensor_id, min(limit, _MAX_READINGS))}


@router.post("/{sensor_id}/read", dependencies=[require_permission(_USE)])
async def read_now(sensor_id: int, db: Annotated[AsyncSession, Depends(get_db)]):
    sensor = await db.get(Sensor, sensor_id)
    if sensor is None:
        raise HTTPException(404, "Unknown sensor")
    value = get_sensor_driver().read(sensor.kind, sensor.address, sensor.channel)
    if value is not None:
        now = utcnow()
        db.add(SensorReading(sensor_id=sensor.id, value=value, ts=now))
        sensor.last_value = value
        sensor.last_read = now
        await db.commit()
    return {"value": value, "unit": sensor.unit}
