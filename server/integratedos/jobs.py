"""Shared streaming job runner.

A *job* is a long-running shell command (system update, dependency install,
test run, git push, docker pull …). Output is buffered in memory and fanned
out to any number of WebSocket subscribers, so a client can open a job, watch
it stream, disconnect, and reconnect without losing the log. Jobs are keyed by
an opaque id and retained briefly after completion.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

_MAX_LINES = 5000


@dataclass
class Job:
    id: str
    label: str
    command: list[str]
    cwd: str | None
    kind: str = "generic"
    status: str = "running"  # running | success | failed | cancelled
    exit_code: int | None = None
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    lines: deque[str] = field(default_factory=lambda: deque(maxlen=_MAX_LINES))
    _subscribers: set[asyncio.Queue] = field(default_factory=set)
    _proc: asyncio.subprocess.Process | None = None

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "command": " ".join(self.command),
        }


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self, kind: str | None = None) -> list[Job]:
        jobs = sorted(self._jobs.values(), key=lambda j: j.started_at, reverse=True)
        return [j for j in jobs if kind is None or j.kind == kind]

    def _prune(self) -> None:
        # Keep the 40 most recent finished jobs.
        finished = [j for j in self._jobs.values() if j.status != "running"]
        finished.sort(key=lambda j: j.finished_at or 0)
        for job in finished[:-40]:
            self._jobs.pop(job.id, None)

    async def start(
        self,
        label: str,
        command: list[str],
        cwd: str | None = None,
        kind: str = "generic",
        env: dict[str, str] | None = None,
    ) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], label=label, command=command, cwd=cwd, kind=kind)
        self._jobs[job.id] = job
        self._prune()
        asyncio.create_task(self._run(job, env))
        return job

    async def _run(self, job: Job, env: dict[str, str] | None) -> None:
        full_env = {**os.environ, **(env or {})}
        try:
            proc = await asyncio.create_subprocess_exec(
                *job.command,
                cwd=job.cwd,
                env=full_env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            self._emit(job, f"failed to start: {exc}")
            job.status = "failed"
            job.exit_code = 127
            job.finished_at = time.time()
            self._close(job)
            return

        job._proc = proc
        assert proc.stdout is not None
        async for raw in proc.stdout:
            self._emit(job, raw.decode(errors="replace").rstrip("\n"))
        await proc.wait()
        job.exit_code = proc.returncode
        if job.status != "cancelled":
            job.status = "success" if proc.returncode == 0 else "failed"
        job.finished_at = time.time()
        self._emit(job, f"\n[{job.status}] exit code {job.exit_code}")
        self._close(job)

    def _emit(self, job: Job, line: str) -> None:
        job.lines.append(line)
        for q in list(job._subscribers):
            q.put_nowait(line)

    def _close(self, job: Job) -> None:
        for q in list(job._subscribers):
            q.put_nowait(None)

    async def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None or job.status != "running" or job._proc is None:
            return False
        job.status = "cancelled"
        try:
            import signal

            os.killpg(os.getpgid(job._proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        return True

    async def subscribe(self, job: Job) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        # Replay history first.
        for line in job.lines:
            q.put_nowait(line)
        if job.status != "running":
            q.put_nowait(None)
        else:
            job._subscribers.add(q)
        return q

    def unsubscribe(self, job: Job, q: asyncio.Queue) -> None:
        job._subscribers.discard(q)


jobs = JobManager()
