from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..audit import audit
from ..db import get_db
from ..models import AuditLog, Module, Role, Session, User
from ..permissions import ALL_PERMISSIONS, WILDCARD
from ..registry import MODULES, MODULES_BY_KEY
from ..security.deps import client_ip, require_permission
from ..security.passwords import hash_password
from ..security.sessions import revoke_user_sessions

router = APIRouter(prefix="/api/admin", tags=["admin"])


class UserCreateBody(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(default="", max_length=128)
    password: str = Field(min_length=8, max_length=256)
    role_id: int


class UserUpdateBody(BaseModel):
    display_name: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, min_length=8, max_length=256)
    role_id: int | None = None
    disabled: bool | None = None


class RoleBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    permissions: list[str]


def _user_row(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role_id": u.role_id,
        "role": u.role.name,
        "disabled": u.disabled,
        "totp_enabled": u.totp_enabled,
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


def _validate_permissions(perms: list[str]) -> list[str]:
    bad = [p for p in perms if p != WILDCARD and p not in ALL_PERMISSIONS]
    if bad:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown permissions: {bad}")
    return sorted(set(perms))


async def _is_last_admin(db: AsyncSession, user: User) -> bool:
    """True if this user is the only enabled user whose role has the wildcard."""
    if WILDCARD not in user.role.permissions:
        return False
    admins = (
        await db.scalars(
            select(User).join(Role).where(User.disabled == False)  # noqa: E712
        )
    ).all()
    live_admins = [u for u in admins if WILDCARD in u.role.permissions]
    return len(live_admins) <= 1


@router.get("/users", dependencies=[require_permission("admin.users")])
async def list_users(db: Annotated[AsyncSession, Depends(get_db)]):
    users = (await db.scalars(select(User).order_by(User.username))).all()
    return {"users": [_user_row(u) for u in users]}


@router.post("/users")
async def create_user(
    body: UserCreateBody,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if await db.scalar(select(User).where(func.lower(User.username) == body.username.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists")
    role = await db.get(Role, body.role_id)
    if role is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Role not found")
    user = User(
        username=body.username,
        display_name=body.display_name or body.username,
        password_hash=hash_password(body.password),
        role_id=role.id,
    )
    db.add(user)
    await db.commit()
    await audit(db, "admin.user_created", f"{body.username} role={role.name}", user=admin, ip=client_ip(request))
    return _user_row(user)


@router.patch("/users/{user_id}")
async def update_user(
    user_id: int,
    body: UserUpdateBody,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    demoting = body.role_id is not None and body.role_id != user.role_id
    disabling = body.disabled is True and not user.disabled
    if (demoting or disabling) and await _is_last_admin(db, user):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot demote or disable the last admin")

    changes = []
    if body.display_name is not None:
        user.display_name = body.display_name
        changes.append("display_name")
    if body.password is not None:
        user.password_hash = hash_password(body.password)
        changes.append("password")
    if body.role_id is not None:
        if await db.get(Role, body.role_id) is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Role not found")
        user.role_id = body.role_id
        changes.append("role")
    if body.disabled is not None:
        user.disabled = body.disabled
        changes.append("disabled" if body.disabled else "enabled")
    await db.commit()
    if body.password is not None or body.disabled or demoting:
        await revoke_user_sessions(db, user.id)
    await audit(db, "admin.user_updated", f"{user.username}: {', '.join(changes)}", user=admin, ip=client_ip(request))
    return _user_row(user)


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot delete yourself")
    if await _is_last_admin(db, user):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot delete the last admin")
    username = user.username
    await db.delete(user)
    await db.commit()
    await audit(db, "admin.user_deleted", username, user=admin, ip=client_ip(request))
    return {"ok": True}


@router.get("/roles", dependencies=[require_permission("admin.users")])
async def list_roles(db: Annotated[AsyncSession, Depends(get_db)]):
    roles = (
        await db.scalars(select(Role).options(selectinload(Role.users)).order_by(Role.id))
    ).all()
    return {
        "roles": [
            {"id": r.id, "name": r.name, "permissions": r.permissions, "user_count": len(r.users)}
            for r in roles
        ],
        "all_permissions": ALL_PERMISSIONS,
    }


@router.post("/roles")
async def create_role(
    body: RoleBody,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if await db.scalar(select(Role).where(func.lower(Role.name) == body.name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Role already exists")
    role = Role(name=body.name)
    role.permissions = _validate_permissions(body.permissions)
    db.add(role)
    await db.commit()
    await audit(db, "admin.role_created", body.name, user=admin, ip=client_ip(request))
    return {"id": role.id, "name": role.name, "permissions": role.permissions}


@router.patch("/roles/{role_id}")
async def update_role(
    role_id: int,
    body: RoleBody,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    role = await db.scalar(
        select(Role).options(selectinload(Role.users)).where(Role.id == role_id)
    )
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
    new_perms = _validate_permissions(body.permissions)
    # Refuse removing the wildcard from the only role that has admin users.
    if WILDCARD in role.permissions and WILDCARD not in new_perms:
        others = (
            await db.scalars(
                select(Role).options(selectinload(Role.users)).where(Role.id != role.id)
            )
        ).all()
        other_admin_roles = [r for r in others if WILDCARD in r.permissions and any(not u.disabled for u in r.users)]
        if not other_admin_roles and any(not u.disabled for u in role.users):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This would leave no admins")
    role.name = body.name
    role.permissions = new_perms
    await db.commit()
    await audit(db, "admin.role_updated", body.name, user=admin, ip=client_ip(request))
    return {"id": role.id, "name": role.name, "permissions": role.permissions}


@router.delete("/roles/{role_id}")
async def delete_role(
    role_id: int,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    role = await db.scalar(
        select(Role).options(selectinload(Role.users)).where(Role.id == role_id)
    )
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
    if role.users:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Role has users assigned")
    await db.delete(role)
    await db.commit()
    await audit(db, "admin.role_deleted", role.name, user=admin, ip=client_ip(request))
    return {"ok": True}


class ModuleToggle(BaseModel):
    enabled: bool


@router.get("/modules", dependencies=[require_permission("admin.modules")])
async def list_modules(db: Annotated[AsyncSession, Depends(get_db)]):
    rows = {m.key: m.enabled for m in (await db.scalars(select(Module))).all()}
    return {
        "modules": [
            {
                "key": spec.key,
                "name": spec.name,
                "description": spec.description,
                "toggleable": spec.toggleable,
                "enabled": True if not spec.toggleable else rows.get(spec.key, spec.default_enabled),
            }
            for spec in MODULES
        ]
    }


@router.post("/modules/{key}")
async def set_module(
    key: str,
    body: ModuleToggle,
    admin: Annotated[User, require_permission("admin.modules")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    spec = MODULES_BY_KEY.get(key)
    if spec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown module")
    if not spec.toggleable:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"The '{key}' module cannot be disabled")
    row = await db.scalar(select(Module).where(Module.key == key))
    if row is None:
        row = Module(key=key, enabled=body.enabled)
        db.add(row)
    else:
        row.enabled = body.enabled
    await db.commit()
    await audit(db, "admin.module_toggle", f"{key}={'on' if body.enabled else 'off'}", user=admin, ip=client_ip(request))
    return {"key": key, "enabled": body.enabled}


class NotificationsBody(BaseModel):
    enabled: bool
    url: str = Field(default="", max_length=500)
    format: str = Field(pattern="^(ntfy|discord|json)$")
    events: list[str]


@router.get("/notifications", dependencies=[require_permission("admin.users")])
async def get_notifications():
    from ..notify import EVENT_LABELS, get_config

    return {"config": await get_config(), "events": EVENT_LABELS}


@router.post("/notifications")
async def set_notifications(
    body: NotificationsBody,
    admin: Annotated[User, require_permission("admin.users")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from ..notify import EVENT_LABELS, NOTIFY_KEY
    from ..sysconfig import set_setting

    bad = [e for e in body.events if e not in EVENT_LABELS]
    if bad:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown events: {bad}")
    if body.enabled and not body.url.startswith(("http://", "https://")):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Webhook URL must be http(s)")
    cfg = {"enabled": body.enabled, "url": body.url, "format": body.format, "events": sorted(set(body.events))}
    await set_setting(db, NOTIFY_KEY, cfg)
    await audit(db, "admin.notifications", f"enabled={body.enabled} format={body.format}", user=admin, ip=client_ip(request))
    return {"ok": True, "config": cfg}


@router.post("/notifications/test")
async def test_notification(
    admin: Annotated[User, require_permission("admin.users")],
):
    from ..notify import _send, get_config

    cfg = await get_config()
    if not cfg["url"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Set a webhook URL first")
    await _send(cfg["url"], cfg["format"], "IntegratedOS: Test", f"Test notification requested by {admin.username}")
    return {"ok": True}


@router.get("/audit", dependencies=[require_permission("admin.audit")])
async def audit_log(
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = 100,
    offset: int = 0,
    action: str = "",
):
    q = select(AuditLog).order_by(desc(AuditLog.id))
    if action:
        q = q.where(AuditLog.action.startswith(action))
    rows = (await db.scalars(q.limit(min(limit, 500)).offset(offset))).all()
    return {
        "entries": [
            {
                "id": r.id,
                "ts": r.ts.isoformat() if r.ts else None,
                "username": r.username,
                "action": r.action,
                "detail": r.detail,
                "ip": r.ip,
            }
            for r in rows
        ]
    }


@router.get("/sessions", dependencies=[require_permission("admin.audit")])
async def list_sessions(db: Annotated[AsyncSession, Depends(get_db)]):
    rows = (await db.scalars(select(Session).order_by(desc(Session.created_at)))).all()
    return {
        "sessions": [
            {
                "id": s.id,
                "username": s.user.username if s.user else "?",
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "expires_at": s.expires_at.isoformat() if s.expires_at else None,
                "ip": s.ip,
                "user_agent": s.user_agent,
            }
            for s in rows
        ]
    }


@router.delete("/sessions/{session_id}")
async def revoke_one_session(
    session_id: int,
    admin: Annotated[User, require_permission("admin.audit")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    row = await db.get(Session, session_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    username = row.user.username if row.user else "?"
    await db.execute(delete(Session).where(Session.id == session_id))
    await db.commit()
    await audit(db, "admin.session_revoked", f"session of {username}", user=admin, ip=client_ip(request))
    return {"ok": True}
