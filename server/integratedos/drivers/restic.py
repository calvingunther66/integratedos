"""restic driver for full-data backups (M).

`restic` is the well-established, deduplicating, encrypted backup tool. It backs
up whole directory trees to a repository (local disk, an attached NAS, or a
cloud/rclone remote) as snapshots you can browse and restore.

The real driver builds argv for the streaming job runner (init/backup/restore/
forget) and parses ``restic snapshots --json`` for the snapshot list. The mock
keeps an in-memory repo + snapshot list so the whole Data Backups UI works with
no restic and no repository.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from dataclasses import dataclass

from ..config import settings
from . import use_mock_drivers


@dataclass
class Snapshot:
    id: str
    time: str
    paths: list[str]
    hostname: str = ""


class ResticDriver:
    def available(self) -> bool:
        return shutil.which(settings.restic_bin) is not None

    def _base_env(self, repo: str) -> dict[str, str]:
        env = {"RESTIC_REPOSITORY": repo}
        if settings.restic_password_file:
            env["RESTIC_PASSWORD_FILE"] = str(settings.restic_password_file)
        return env

    def env_for_job(self, repo: str) -> dict[str, str]:
        return self._base_env(repo)

    # --- argv builders for the streaming job runner ---
    def init_argv(self, repo: str) -> list[str]:
        return [settings.restic_bin, "init"]

    def backup_argv(self, repo: str, paths: list[str], tag: str = "integratedos") -> list[str]:
        return [settings.restic_bin, "backup", "--tag", tag, *paths]

    def restore_argv(self, repo: str, snapshot_id: str, target: str) -> list[str]:
        return [settings.restic_bin, "restore", snapshot_id, "--target", target]

    def forget_argv(self, repo: str, keep_last: int, keep_daily: int) -> list[str]:
        return [
            settings.restic_bin, "forget", "--prune",
            "--keep-last", str(keep_last), "--keep-daily", str(keep_daily),
        ]

    async def _run(self, argv: list[str], repo: str, timeout: float = 60) -> tuple[int, str]:
        import os

        proc = await asyncio.create_subprocess_exec(
            *argv,
            env={**os.environ, **self._base_env(repo)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "timed out"
        return proc.returncode or 0, out.decode(errors="replace")

    async def is_initialized(self, repo: str) -> bool:
        if not repo:
            return False
        code, _ = await self._run([settings.restic_bin, "cat", "config"], repo, timeout=20)
        return code == 0

    async def snapshots(self, repo: str) -> list[Snapshot]:
        code, out = await self._run([settings.restic_bin, "snapshots", "--json"], repo, timeout=30)
        if code != 0:
            return []
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            return []
        return [
            Snapshot(
                id=(s.get("short_id") or s.get("id", ""))[:12],
                time=s.get("time", ""),
                paths=s.get("paths", []),
                hostname=s.get("hostname", ""),
            )
            for s in data
        ]


class MockResticDriver(ResticDriver):
    def __init__(self) -> None:
        self._inited: set[str] = set()
        self._snaps: dict[str, list[Snapshot]] = {}

    def available(self) -> bool:
        return True

    async def is_initialized(self, repo: str) -> bool:
        return repo in self._inited

    async def snapshots(self, repo: str) -> list[Snapshot]:
        return list(reversed(self._snaps.get(repo, [])))

    # Mock "actions" invoked by the module instead of real jobs.
    def mock_init(self, repo: str) -> None:
        self._inited.add(repo)
        self._snaps.setdefault(repo, [])

    def mock_backup(self, repo: str, paths: list[str]) -> Snapshot:
        self._inited.add(repo)
        snap = Snapshot(
            id=f"{int(time.time()) % 0xFFFFFF:06x}"[:12],
            time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            paths=paths,
            hostname="integratedos-mock",
        )
        self._snaps.setdefault(repo, []).append(snap)
        return snap

    def mock_forget(self, repo: str, keep_last: int) -> None:
        snaps = self._snaps.get(repo, [])
        if len(snaps) > keep_last:
            self._snaps[repo] = snaps[-keep_last:]


_driver: ResticDriver | None = None


def get_restic_driver() -> ResticDriver:
    global _driver
    if _driver is None:
        _driver = MockResticDriver() if use_mock_drivers() else ResticDriver()
    return _driver
