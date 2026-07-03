from __future__ import annotations

from typing import Annotated

from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import audit
from ..db import get_db
from ..models import ScheduledTask, TaskRun, User
from ..scheduler import run_task, schedule_job, unschedule_job
from ..security.deps import client_ip, require_permission

from ..modstate import require_module

router = APIRouter(prefix="/api/tasks", tags=["tasks"], dependencies=[require_module("tasks")])


class TaskCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    cron: str = Field(min_length=1, max_length=64)
    command: str = Field(min_length=1, max_length=4000)
    enabled: bool = True
    timeout_seconds: int = Field(default=300, ge=1, le=86400)


class TaskUpdateBody(BaseModel):
    name: str | None = None
    cron: str | None = None
    command: str | None = None
    enabled: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=1, le=86400)


def _validate_cron(cron: str) -> None:
    try:
        CronTrigger.from_crontab(cron)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid cron expression: {exc}")


def _payload(t: ScheduledTask) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "cron": t.cron,
        "command": t.command,
        "enabled": t.enabled,
        "timeout_seconds": t.timeout_seconds,
        "created_by": t.created_by,
    }


@router.get("", dependencies=[require_permission("tasks.manage")])
async def list_tasks(db: Annotated[AsyncSession, Depends(get_db)]):
    tasks = (await db.scalars(select(ScheduledTask).order_by(ScheduledTask.id))).all()
    return {"tasks": [_payload(t) for t in tasks]}


@router.post("")
async def create_task(
    body: TaskCreateBody,
    user: Annotated[User, require_permission("tasks.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _validate_cron(body.cron)
    task = ScheduledTask(
        name=body.name,
        cron=body.cron,
        command=body.command,
        enabled=body.enabled,
        timeout_seconds=body.timeout_seconds,
        created_by=user.username,
    )
    db.add(task)
    await db.commit()
    schedule_job(task)
    await audit(db, "tasks.created", f"{body.name}: {body.cron} :: {body.command[:200]}", user=user, ip=client_ip(request))
    return _payload(task)


@router.patch("/{task_id}")
async def update_task(
    task_id: int,
    body: TaskUpdateBody,
    user: Annotated[User, require_permission("tasks.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await db.get(ScheduledTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    if body.cron is not None:
        _validate_cron(body.cron)
        task.cron = body.cron
    if body.name is not None:
        task.name = body.name
    if body.command is not None:
        task.command = body.command
    if body.enabled is not None:
        task.enabled = body.enabled
    if body.timeout_seconds is not None:
        task.timeout_seconds = body.timeout_seconds
    await db.commit()
    schedule_job(task)
    await audit(db, "tasks.updated", task.name, user=user, ip=client_ip(request))
    return _payload(task)


@router.delete("/{task_id}")
async def delete_task(
    task_id: int,
    user: Annotated[User, require_permission("tasks.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await db.get(ScheduledTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    unschedule_job(task_id)
    name = task.name
    await db.delete(task)
    await db.commit()
    await audit(db, "tasks.deleted", name, user=user, ip=client_ip(request))
    return {"ok": True}


@router.post("/{task_id}/run")
async def run_now(
    task_id: int,
    user: Annotated[User, require_permission("tasks.manage")],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await db.get(ScheduledTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    await audit(db, "tasks.run_now", task.name, user=user, ip=client_ip(request))
    run_id = await run_task(task_id, force=True)
    return {"ok": True, "run_id": run_id}


@router.get("/{task_id}/runs", dependencies=[require_permission("tasks.manage")])
async def task_runs(task_id: int, db: Annotated[AsyncSession, Depends(get_db)]):
    runs = (
        await db.scalars(
            select(TaskRun).where(TaskRun.task_id == task_id).order_by(desc(TaskRun.id)).limit(20)
        )
    ).all()
    return {
        "runs": [
            {
                "id": r.id,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "exit_code": r.exit_code,
                "output": r.output,
            }
            for r in runs
        ]
    }
