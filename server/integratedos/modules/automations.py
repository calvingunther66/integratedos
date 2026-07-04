"""Automations (J): event→action rules — the glue between everything.

A rule pairs a **trigger** with an **action**:

  trigger:  metric (CPU/mem/disk/temp crosses a threshold)
            schedule (a cron expression)
            webhook (an inbound HTTP call to a secret URL)
  action:   notify (send the configured webhook notification)
            run_task (run a Scheduled Task now)
            service (start/stop/restart an allowlisted systemd unit)
            data_backup (kick a restic data backup)

Metric rules are evaluated on a background loop and fire on the *crossing*
(edge), not every tick. Schedule rules run via APScheduler. Webhook rules fire
when their secret URL is hit — e.g. `curl -X POST .../api/automations/hooks/<token>`.
This is the classic "if disk > 90% then notify + back up" recipe, generalised.
"""

from __future__ import annotations

import secrets
from typing import Annotated

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..config import settings
from ..db import db_session, get_db
from ..drivers import system as sysdrv
from ..drivers.systemd import get_systemd_driver
from ..models import AutomationRule, ScheduledTask, User, utcnow
from ..modstate import require_module
from ..scheduler import get_scheduler
from ..security.deps import client_ip, require_permission

router = APIRouter(prefix="/api/automations", tags=["automations"], dependencies=[require_module("automations")])

_PERM = "automations.manage"

TRIGGER_TYPES = {"metric", "schedule", "webhook"}
ACTION_TYPES = {"notify", "run_task", "service", "data_backup"}
METRICS = {"cpu": "CPU %", "memory": "Memory %", "disk": "Disk %", "temp": "Temperature °C"}
OPS = {">", "<"}
SERVICE_ACTIONS = {"start", "stop", "restart"}


class RuleBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    enabled: bool = True
    trigger_type: str
    trigger: dict = Field(default_factory=dict)
    action_type: str
    action: dict = Field(default_factory=dict)


class UpdateBody(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None
    trigger_type: str | None = None
    trigger: dict | None = None
    action_type: str | None = None
    action: dict | None = None


def _validate(trigger_type: str, trigger: dict, action_type: str, action: dict) -> None:
    if trigger_type not in TRIGGER_TYPES:
        raise HTTPException(400, f"trigger_type must be one of {sorted(TRIGGER_TYPES)}")
    if action_type not in ACTION_TYPES:
        raise HTTPException(400, f"action_type must be one of {sorted(ACTION_TYPES)}")

    if trigger_type == "metric":
        if trigger.get("metric") not in METRICS:
            raise HTTPException(400, f"trigger.metric must be one of {sorted(METRICS)}")
        if trigger.get("op") not in OPS:
            raise HTTPException(400, "trigger.op must be '>' or '<'")
        try:
            float(trigger.get("threshold"))
        except (TypeError, ValueError):
            raise HTTPException(400, "trigger.threshold must be a number")
    elif trigger_type == "schedule":
        try:
            CronTrigger.from_crontab(str(trigger.get("cron", "")))
        except ValueError as exc:
            raise HTTPException(400, f"Invalid cron: {exc}")

    if action_type == "service":
        if action.get("action") not in SERVICE_ACTIONS:
            raise HTTPException(400, f"action.action must be one of {sorted(SERVICE_ACTIONS)}")
        unit = action.get("unit", "")
        allow = settings.service_allowlist_set
        if "*" not in allow and unit not in allow:
            raise HTTPException(400, f"Service '{unit}' is not in the allowlist")
    elif action_type == "notify":
        if not str(action.get("message", "")).strip():
            raise HTTPException(400, "action.message is required")


def _serialize(rule: AutomationRule) -> dict:
    out = {
        "id": rule.id,
        "name": rule.name,
        "enabled": rule.enabled,
        "trigger_type": rule.trigger_type,
        "trigger": rule.trigger,
        "action_type": rule.action_type,
        "action": rule.action,
        "last_fired": rule.last_fired.isoformat() if rule.last_fired else None,
        "fire_count": rule.fire_count,
        "created_at": rule.created_at.isoformat(),
    }
    if rule.trigger_type == "webhook" and rule.hook_token:
        out["hook_path"] = f"/api/automations/hooks/{rule.hook_token}"
    return out


# ---------------- action execution ----------------


async def execute_action(rule: AutomationRule, reason: str) -> str:
    """Run a rule's action. Returns a short human summary; never raises."""
    action, cfg = rule.action_type, rule.action
    try:
        if action == "notify":
            from ..notify import send_direct

            msg = f"{cfg.get('message', rule.name)}\n({reason})"
            sent = await send_direct(f"Automation: {rule.name}", msg)
            return "notification sent" if sent else "notify skipped (no webhook configured)"

        if action == "run_task":
            from ..scheduler import run_task

            run_id = await run_task(int(cfg["task_id"]), force=True)
            return f"ran task #{cfg['task_id']} (run {run_id})" if run_id else "task not found"

        if action == "service":
            drv = get_systemd_driver()
            code, out = await drv.control(cfg["action"], cfg["unit"])
            return f"{cfg['action']} {cfg['unit']}: exit {code}"

        if action == "data_backup":
            from .vault import run_data_backup

            snap = await run_data_backup()
            return f"data backup: {snap}"
    except Exception as exc:  # an action must not crash the loop/scheduler
        return f"action error: {exc}"
    return "no-op"


async def _fire(rule_id: int, reason: str) -> None:
    """Load a rule, run its action, and record the firing."""
    async with db_session() as db:
        rule = await db.get(AutomationRule, rule_id)
        if rule is None or not rule.enabled:
            return
        summary = await execute_action(rule, reason)
        rule.fire_count += 1
        rule.last_fired = utcnow()
        await db.commit()
    from ..notify import log

    log.info("automation '%s' fired: %s (%s)", rule_id, summary, reason)


# ---------------- schedule + metric loop wiring ----------------


def _schedule_job(rule: AutomationRule) -> None:
    sched = get_scheduler()
    job_id = f"automation-{rule.id}"
    if sched.get_job(job_id):
        sched.remove_job(job_id)
    if not rule.enabled or rule.trigger_type != "schedule":
        return
    try:
        trigger = CronTrigger.from_crontab(str(rule.trigger.get("cron", "")))
    except ValueError:
        return
    sched.add_job(_fire, trigger, args=[rule.id, "schedule"], id=job_id, replace_existing=True)


def _unschedule(rule_id: int) -> None:
    sched = get_scheduler()
    job_id = f"automation-{rule_id}"
    if sched.get_job(job_id):
        sched.remove_job(job_id)


async def init_automation_schedules() -> None:
    async with db_session() as db:
        rules = (await db.scalars(select(AutomationRule).where(AutomationRule.trigger_type == "schedule"))).all()
    for rule in rules:
        _schedule_job(rule)


def _metric_value(snap: dict, metric: str) -> float | None:
    if metric == "cpu":
        return snap.get("cpu_percent")
    if metric == "memory":
        return (snap.get("memory") or {}).get("percent")
    if metric == "disk":
        return (snap.get("disk") or {}).get("percent")
    if metric == "temp":
        return snap.get("temperature_c")
    return None


async def automation_monitor() -> None:
    """Evaluate metric rules against live stats; fire on threshold crossings."""
    import asyncio

    from ..modstate import is_enabled

    while True:
        try:
            await asyncio.sleep(max(5, settings.automation_poll_seconds))
            if not await is_enabled("automations"):
                continue
            snap = sysdrv.snapshot()
            async with db_session() as db:
                rules = (
                    await db.scalars(
                        select(AutomationRule).where(
                            AutomationRule.trigger_type == "metric", AutomationRule.enabled == True  # noqa: E712
                        )
                    )
                ).all()
                for rule in rules:
                    t = rule.trigger
                    value = _metric_value(snap, t.get("metric"))
                    if value is None:
                        continue
                    threshold = float(t["threshold"])
                    over = value > threshold if t["op"] == ">" else value < threshold
                    if over and not rule.last_state:
                        reason = f"{METRICS[t['metric']]} {value:.1f} {t['op']} {threshold:g}"
                        summary = await execute_action(rule, reason)
                        rule.fire_count += 1
                        rule.last_fired = utcnow()
                        from ..notify import log

                        log.info("automation '%s' fired: %s (%s)", rule.id, summary, reason)
                    rule.last_state = over
                await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:  # keep the loop alive across transient errors
            continue


# ---------------- API ----------------


@router.get("/meta", dependencies=[require_permission(_PERM)])
async def meta(db: Annotated[AsyncSession, Depends(get_db)]):
    tasks = (await db.scalars(select(ScheduledTask))).all()
    return {
        "trigger_types": sorted(TRIGGER_TYPES),
        "action_types": sorted(ACTION_TYPES),
        "metrics": METRICS,
        "ops": sorted(OPS),
        "service_actions": sorted(SERVICE_ACTIONS),
        "services": sorted(settings.service_allowlist_set),
        "tasks": [{"id": t.id, "name": t.name} for t in tasks],
    }


@router.get("", dependencies=[require_permission(_PERM)])
async def list_rules(db: Annotated[AsyncSession, Depends(get_db)]):
    rules = (await db.scalars(select(AutomationRule).order_by(AutomationRule.id))).all()
    return {"rules": [_serialize(r) for r in rules]}


@router.post("")
async def create_rule(
    body: RuleBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _validate(body.trigger_type, body.trigger, body.action_type, body.action)
    rule = AutomationRule(
        name=body.name,
        enabled=body.enabled,
        trigger_type=body.trigger_type,
        action_type=body.action_type,
    )
    rule.trigger = body.trigger
    rule.action = body.action
    if body.trigger_type == "webhook":
        rule.hook_token = secrets.token_urlsafe(18)[:24]
    db.add(rule)
    await db.flush()
    await audit(db, "automations.create", f"'{rule.name}' [{rule.trigger_type}→{rule.action_type}]", user=user, ip=client_ip(request), commit=False)
    await db.commit()
    _schedule_job(rule)
    return _serialize(rule)


@router.patch("/{rule_id}")
async def update_rule(
    rule_id: int,
    body: UpdateBody,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    rule = await db.get(AutomationRule, rule_id)
    if rule is None:
        raise HTTPException(404, "Unknown rule")
    data = body.model_dump(exclude_unset=True)
    new_tt = data.get("trigger_type", rule.trigger_type)
    new_trig = data.get("trigger", rule.trigger)
    new_at = data.get("action_type", rule.action_type)
    new_act = data.get("action", rule.action)
    _validate(new_tt, new_trig, new_at, new_act)

    if "name" in data:
        rule.name = data["name"]
    if "enabled" in data:
        rule.enabled = data["enabled"]
    rule.trigger_type = new_tt
    rule.trigger = new_trig
    rule.action_type = new_at
    rule.action = new_act
    if new_tt == "webhook" and not rule.hook_token:
        rule.hook_token = secrets.token_urlsafe(18)[:24]
    rule.last_state = False  # reset edge state on edit
    await audit(db, "automations.update", f"'{rule.name}'", user=user, ip=client_ip(request), commit=False)
    await db.commit()
    _schedule_job(rule)
    return _serialize(rule)


@router.delete("/{rule_id}")
async def delete_rule(
    rule_id: int,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    rule = await db.get(AutomationRule, rule_id)
    if rule is None:
        raise HTTPException(404, "Unknown rule")
    _unschedule(rule_id)
    await audit(db, "automations.delete", f"'{rule.name}'", user=user, ip=client_ip(request), commit=False)
    await db.delete(rule)
    await db.commit()
    return {"ok": True}


@router.post("/{rule_id}/test")
async def test_rule(
    rule_id: int,
    user: Annotated[User, require_permission(_PERM)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    rule = await db.get(AutomationRule, rule_id)
    if rule is None:
        raise HTTPException(404, "Unknown rule")
    summary = await execute_action(rule, "manual test")
    rule.fire_count += 1
    rule.last_fired = utcnow()
    await audit(db, "automations.test", f"'{rule.name}': {summary}", user=user, ip=client_ip(request), commit=False)
    await db.commit()
    return {"ok": True, "result": summary}


@router.post("/hooks/{token}")
async def inbound_hook(token: str, db: Annotated[AsyncSession, Depends(get_db)]):
    """PUBLIC: fire the webhook rule matching this secret token. No auth —
    the token in the URL is the secret."""
    rule = await db.scalar(select(AutomationRule).where(AutomationRule.hook_token == token))
    if rule is None or rule.trigger_type != "webhook":
        raise HTTPException(404, "Unknown hook")
    if not rule.enabled:
        raise HTTPException(409, "Rule is disabled")
    summary = await execute_action(rule, "inbound webhook")
    rule.fire_count += 1
    rule.last_fired = utcnow()
    await db.commit()
    return {"ok": True, "rule": rule.name, "result": summary}
