from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditLog, User


async def audit(
    db: AsyncSession,
    action: str,
    detail: str = "",
    user: User | None = None,
    username: str = "",
    ip: str = "",
    commit: bool = True,
) -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            username=user.username if user else username,
            action=action,
            detail=detail[:4000],
            ip=ip[:64],
        )
    )
    if commit:
        await db.commit()
