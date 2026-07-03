"""First-run seeding: default roles and storage directories."""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import Role, User
from .permissions import SEED_ROLES
from .security.passwords import hash_password


async def seed_roles(db: AsyncSession) -> None:
    for name, perms in SEED_ROLES.items():
        existing = await db.scalar(select(Role).where(Role.name == name))
        if existing is None:
            db.add(Role(name=name, permissions_json=json.dumps(perms)))
    await db.commit()


async def create_admin_user(db: AsyncSession, username: str, password: str) -> User:
    await seed_roles(db)
    admin_role = await db.scalar(select(Role).where(Role.name == "Admin"))
    assert admin_role is not None
    existing = await db.scalar(select(User).where(User.username == username))
    if existing is not None:
        raise ValueError(f"User '{username}' already exists")
    user = User(
        username=username,
        display_name=username,
        password_hash=hash_password(password),
        role_id=admin_role.id,
    )
    db.add(user)
    await db.commit()
    return user


def ensure_dirs() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.files_root / "users").mkdir(parents=True, exist_ok=True)
    (settings.files_root / "shared").mkdir(parents=True, exist_ok=True)
    settings.apps_data_dir.mkdir(parents=True, exist_ok=True)
    settings.dev_workspace.parent.mkdir(parents=True, exist_ok=True)
