"""Outbound webhook notifications (ntfy, Discord, or generic JSON).

Configured system-wide in the ``settings`` table under key ``notifications``:

    {"enabled": true, "url": "https://ntfy.sh/mytopic", "format": "ntfy",
     "events": ["auth.login_failed", "tasks.failed", "update.run", "power"]}

Sends are fire-and-forget with a short timeout — a dead webhook must never
slow down or break the app.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from .db import db_session
from .sysconfig import get_setting

log = logging.getLogger(__name__)

NOTIFY_KEY = "notifications"

EVENT_LABELS: dict[str, str] = {
    "auth.login": "Successful sign-in",
    "auth.login_failed": "Failed sign-in attempt",
    "tasks.failed": "Scheduled task failed",
    "update.run": "System update started",
    "power": "Reboot / shutdown triggered",
    "backup": "Backup completed",
    "tracker.arrived": "Tracked device came in range",
    "tracker.left": "Tracked device left range",
    "automation.fired": "Automation rule fired",
    "status.down": "Monitored service went down",
    "status.up": "Monitored service recovered",
}

DEFAULT_CONFIG = {
    "enabled": False,
    "url": "",
    "format": "ntfy",  # ntfy | discord | json
    "events": ["auth.login_failed", "tasks.failed"],
}


async def get_config() -> dict:
    async with db_session() as db:
        cfg = await get_setting(db, NOTIFY_KEY, None)
    merged = {**DEFAULT_CONFIG, **(cfg or {})}
    return merged


async def _send(url: str, fmt: str, title: str, message: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            if fmt == "discord":
                await client.post(url, json={"content": f"**{title}**\n{message}"})
            elif fmt == "json":
                await client.post(url, json={"title": title, "message": message, "source": "integratedos"})
            else:  # ntfy: plain text body, title header
                await client.post(url, content=message.encode(), headers={"Title": title})
    except httpx.HTTPError as exc:
        log.warning("notification send failed: %s", exc)


def notify(event: str, message: str) -> None:
    """Queue a notification for `event` if enabled; never raises, never blocks."""

    async def task() -> None:
        try:
            cfg = await get_config()
            if not cfg["enabled"] or not cfg["url"] or event not in cfg["events"]:
                return
            title = f"IntegratedOS: {EVENT_LABELS.get(event, event)}"
            await _send(cfg["url"], cfg["format"], title, message)
        except Exception as exc:  # never let notifications break callers
            log.warning("notification error: %s", exc)

    try:
        asyncio.get_running_loop().create_task(task())
    except RuntimeError:
        pass  # no loop (sync context) — skip


async def send_direct(title: str, message: str) -> bool:
    """Send a notification unconditionally (if a webhook is configured).

    Used by automation "notify" actions, where the whole point of the rule is
    to send — so it isn't gated on the per-event subscription list. Returns
    whether a send was attempted.
    """
    cfg = await get_config()
    if not cfg["enabled"] or not cfg["url"]:
        return False
    await _send(cfg["url"], cfg["format"], f"IntegratedOS: {title}", message)
    return True
