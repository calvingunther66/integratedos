"""Cron scheduler for user-defined tasks (APScheduler + own DB persistence)."""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from .db import db_session
from .models import ScheduledTask, TaskRun, utcnow

log = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None
_MAX_OUTPUT = 64 * 1024


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


async def run_task(task_id: int, force: bool = False) -> int | None:
    """Execute one scheduled task and record a TaskRun. Returns the run id."""
    async with db_session() as db:
        task = await db.get(ScheduledTask, task_id)
        if task is None or (not task.enabled and not force):
            return None
        run = TaskRun(task_id=task.id)
        db.add(run)
        await db.commit()
        run_id, command, timeout = run.id, task.command, task.timeout_seconds

    output = ""
    exit_code: int | None = None
    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            exit_code = proc.returncode
            output = out.decode(errors="replace")
        except asyncio.TimeoutError:
            proc.kill()
            exit_code = 124
            output = f"(killed after {timeout}s timeout)"
    except OSError as exc:
        exit_code = 127
        output = str(exc)

    if len(output) > _MAX_OUTPUT:
        output = output[:_MAX_OUTPUT] + "\n... (truncated)"

    async with db_session() as db:
        run = await db.get(TaskRun, run_id)
        if run is not None:
            run.finished_at = utcnow()
            run.exit_code = exit_code
            run.output = output
            await db.commit()
    if exit_code not in (0, None):
        from .notify import notify

        notify("tasks.failed", f"Task #{task_id} exited with code {exit_code}:\n{output[-500:]}")
    return run_id


def schedule_job(task: ScheduledTask) -> None:
    sched = get_scheduler()
    job_id = f"task-{task.id}"
    if sched.get_job(job_id):
        sched.remove_job(job_id)
    if not task.enabled:
        return
    try:
        trigger = CronTrigger.from_crontab(task.cron)
    except ValueError as exc:
        log.warning("Task %s has invalid cron %r: %s", task.id, task.cron, exc)
        return
    sched.add_job(run_task, trigger, args=[task.id], id=job_id, replace_existing=True)


def unschedule_job(task_id: int) -> None:
    sched = get_scheduler()
    job_id = f"task-{task_id}"
    if sched.get_job(job_id):
        sched.remove_job(job_id)


async def start_scheduler() -> None:
    sched = get_scheduler()
    async with db_session() as db:
        tasks = (await db.scalars(select(ScheduledTask))).all()
    for task in tasks:
        schedule_job(task)
    sched.start()


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None
