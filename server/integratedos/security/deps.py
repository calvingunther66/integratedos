from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, WebSocket, WebSocketException, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..models import User
from ..permissions import role_has
from .sessions import COOKIE_NAME, resolve_session


async def get_current_user(
    request: Request, db: Annotated[AsyncSession, Depends(get_db)]
) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user = await resolve_session(db, token)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(perm: str):
    async def checker(user: CurrentUser) -> User:
        if not role_has(user.role.permissions, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {perm}")
        return user

    return Depends(checker)


async def ws_current_user(websocket: WebSocket, db: AsyncSession, perm: str) -> User:
    """Authenticate a WebSocket handshake via the session cookie."""
    token = websocket.cookies.get(COOKIE_NAME)
    user = await resolve_session(db, token) if token else None
    if user is None:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason="Not authenticated")
    if not role_has(user.role.permissions, perm):
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason="Forbidden")
    return user


def client_ip(request: Request) -> str:
    # Behind cloudflared everything arrives from loopback; CF adds the real IP.
    cf = request.headers.get("cf-connecting-ip")
    if cf:
        return cf
    return request.client.host if request.client else ""
