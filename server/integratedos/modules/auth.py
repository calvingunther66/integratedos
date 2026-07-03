from __future__ import annotations

import time
from typing import Annotated

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import get_db
from ..models import User
from ..notify import notify
from ..permissions import ALL_PERMISSIONS
from ..security.deps import CurrentUser, client_ip
from ..security.passwords import hash_password, verify_password
from ..security.sessions import COOKIE_NAME, create_session, revoke_session, revoke_user_sessions

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Simple in-memory login throttle: (key -> [timestamps]).
_attempts: dict[str, list[float]] = {}
_MAX_ATTEMPTS = 8
_WINDOW = 300.0


def _throttled(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _attempts.get(key, []) if now - t < _WINDOW]
    _attempts[key] = hits
    return len(hits) >= _MAX_ATTEMPTS


def _record_attempt(key: str) -> None:
    _attempts.setdefault(key, []).append(time.monotonic())


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)
    totp_code: str = Field(default="", max_length=8)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=256)


class TotpEnableRequest(BaseModel):
    code: str


class TotpDisableRequest(BaseModel):
    password: str


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role.name,
        "permissions": user.role.permissions,
        "totp_enabled": user.totp_enabled,
    }


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    ip = client_ip(request)
    key = f"{ip}:{body.username.lower()}"
    if _throttled(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts; try later")

    user = await db.scalar(select(User).where(User.username == body.username))
    if user is None or user.disabled or not verify_password(user.password_hash, body.password):
        _record_attempt(key)
        await audit(db, "auth.login_failed", f"username={body.username}", username=body.username, ip=ip)
        notify("auth.login_failed", f"Failed login for '{body.username}' from {ip}")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")

    if user.totp_enabled:
        if not body.totp_code:
            # Password OK, TOTP required — client should prompt for the code.
            return {"totp_required": True}
        if not pyotp.TOTP(user.totp_secret or "").verify(body.totp_code, valid_window=1):
            _record_attempt(key)
            await audit(db, "auth.totp_failed", user=user, ip=ip)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid one-time code")

    token = await create_session(db, user, ip, request.headers.get("user-agent", ""))
    await audit(db, "auth.login", user=user, ip=ip)
    notify("auth.login", f"{user.username} signed in from {ip}")
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"user": user_payload(user)}


@router.post("/logout")
async def logout(
    request: Request, response: Response, db: Annotated[AsyncSession, Depends(get_db)]
):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await revoke_session(db, token)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
async def me(user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    from ..modstate import enabled_map

    return {
        "user": user_payload(user),
        "all_permissions": ALL_PERMISSIONS,
        "modules": await enabled_map(db),
    }


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    user: CurrentUser,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    await revoke_user_sessions(db, user.id)
    await audit(db, "auth.password_changed", user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/totp/setup")
async def totp_setup(user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    if user.totp_enabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "TOTP already enabled")
    secret = pyotp.random_base32()
    user.totp_secret = secret
    await db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name="IntegratedOS")
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/totp/enable")
async def totp_enable(
    body: TotpEnableRequest,
    user: CurrentUser,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not user.totp_secret:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Run setup first")
    if not pyotp.TOTP(user.totp_secret).verify(body.code, valid_window=1):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid code")
    user.totp_enabled = True
    await db.commit()
    await audit(db, "auth.totp_enabled", user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/totp/disable")
async def totp_disable(
    body: TotpDisableRequest,
    user: CurrentUser,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not verify_password(user.password_hash, body.password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password is incorrect")
    user.totp_enabled = False
    user.totp_secret = None
    await db.commit()
    await audit(db, "auth.totp_disabled", user=user, ip=client_ip(request))
    return {"ok": True}
