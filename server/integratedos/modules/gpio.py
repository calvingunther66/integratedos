from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..drivers.gpio import GpioError, get_gpio_driver
from ..models import GpioPin, User
from ..security.deps import client_ip, require_permission

from ..modstate import require_module

router = APIRouter(prefix="/api/gpio", tags=["gpio"], dependencies=[require_module("gpio")])

# BCM lines exposed on the 40-pin header.
VALID_LINES = set(range(0, 28))


class PinCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    line: int
    direction: str = Field(pattern="^(in|out)$")


class PinSet(BaseModel):
    state: bool


def _driver():
    try:
        return get_gpio_driver()
    except GpioError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))


def _pin_payload(pin: GpioPin, live: bool | None) -> dict:
    return {
        "id": pin.id,
        "name": pin.name,
        "line": pin.line,
        "direction": pin.direction,
        "state": live if live is not None else pin.state,
    }


@router.get("/pins", dependencies=[require_permission("gpio.use")])
async def list_pins(db: Annotated[AsyncSession, Depends(get_db)]):
    pins = (await db.scalars(select(GpioPin).order_by(GpioPin.line))).all()
    drv = _driver()
    payload = []
    for pin in pins:
        try:
            live = drv.read(pin.line)
        except GpioError:
            live = None
        payload.append(_pin_payload(pin, live))
    return {"pins": payload}


@router.post("/pins")
async def create_pin(
    body: PinCreate,
    user: Annotated[User, require_permission("gpio.use")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if body.line not in VALID_LINES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Line must be a BCM number 0-27")
    existing = await db.scalar(select(GpioPin).where(GpioPin.line == body.line))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Line {body.line} is already configured")
    drv = _driver()
    try:
        drv.setup(body.line, body.direction, initial=False)
    except (GpioError, OSError) as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"GPIO setup failed: {exc}")
    pin = GpioPin(name=body.name, line=body.line, direction=body.direction, state=False)
    db.add(pin)
    await db.commit()
    await audit(db, "gpio.pin_created", f"{body.name} line={body.line} {body.direction}", user=user, ip=client_ip(request))
    return _pin_payload(pin, None)


@router.post("/pins/{pin_id}/set")
async def set_pin(
    pin_id: int,
    body: PinSet,
    user: Annotated[User, require_permission("gpio.use")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    pin = await db.get(GpioPin, pin_id)
    if pin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pin not found")
    if pin.direction != "out":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pin is not an output")
    drv = _driver()
    try:
        drv.write(pin.line, body.state)
    except (GpioError, OSError) as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"GPIO write failed: {exc}")
    pin.state = body.state
    await db.commit()
    await audit(db, "gpio.set", f"{pin.name} (line {pin.line}) -> {'HIGH' if body.state else 'LOW'}", user=user, ip=client_ip(request))
    return _pin_payload(pin, body.state)


@router.delete("/pins/{pin_id}")
async def delete_pin(
    pin_id: int,
    user: Annotated[User, require_permission("gpio.use")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    pin = await db.get(GpioPin, pin_id)
    if pin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pin not found")
    try:
        _driver().release(pin.line)
    except (GpioError, OSError):
        pass
    await db.delete(pin)
    await db.commit()
    await audit(db, "gpio.pin_deleted", f"{pin.name} line={pin.line}", user=user, ip=client_ip(request))
    return {"ok": True}


async def restore_pins() -> None:
    """Re-apply configured pins on startup (called from app lifespan)."""
    from ..db import db_session

    async with db_session() as db:
        pins = (await db.scalars(select(GpioPin))).all()
    if not pins:
        return
    try:
        drv = get_gpio_driver()
    except GpioError:
        return
    for pin in pins:
        try:
            drv.setup(pin.line, pin.direction, initial=pin.state)
        except (GpioError, OSError):
            continue
