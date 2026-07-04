"""Runtime module enable/disable state, backed by the ``modules`` table."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import db_session
from .models import Module
from .registry import MODULES, MODULES_BY_KEY


async def seed_modules(db: AsyncSession) -> None:
    existing = {m.key for m in (await db.scalars(select(Module))).all()}
    for spec in MODULES:
        if spec.key not in existing:
            db.add(Module(key=spec.key, enabled=spec.default_enabled))
    await db.commit()


async def enabled_map(db: AsyncSession) -> dict[str, bool]:
    rows = {m.key: m.enabled for m in (await db.scalars(select(Module))).all()}
    # Non-toggleable modules are always on; unknown/new keys default on.
    result = {}
    for spec in MODULES:
        result[spec.key] = True if not spec.toggleable else rows.get(spec.key, spec.default_enabled)
    return result


async def is_enabled(key: str) -> bool:
    spec = MODULES_BY_KEY.get(key)
    if spec is None or not spec.toggleable:
        return True
    async with db_session() as db:
        row = await db.scalar(select(Module).where(Module.key == key))
        return row.enabled if row else spec.default_enabled


def require_module(key: str):
    """FastAPI dependency: 409 if the named module is disabled."""

    async def checker() -> None:
        if not await is_enabled(key):
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"The '{key}' module is currently disabled"
            )

    from fastapi import Depends

    return Depends(checker)
