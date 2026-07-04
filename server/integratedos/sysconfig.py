"""Typed access to the ``settings`` key/value table."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Setting


async def get_setting(db: AsyncSession, key: str, default: Any = None) -> Any:
    row = await db.scalar(select(Setting).where(Setting.key == key))
    if row is None:
        return default
    try:
        return json.loads(row.value_json)
    except json.JSONDecodeError:
        return default


async def set_setting(db: AsyncSession, key: str, value: Any) -> None:
    row = await db.scalar(select(Setting).where(Setting.key == key))
    if row is None:
        row = Setting(key=key)
        db.add(row)
    row.value_json = json.dumps(value)
    await db.commit()
