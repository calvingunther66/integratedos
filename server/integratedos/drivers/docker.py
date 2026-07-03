"""Docker / docker-compose driver.

Apps are installed as per-app compose projects under
``settings.apps_data_dir/<key>``. The real driver shells out to
``docker``/``docker compose``; the mock keeps an in-memory project table so
the Apps UI is fully exercisable off-device.
"""

from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..config import settings
from . import use_mock_drivers


@dataclass
class ContainerState:
    key: str
    running: bool
    status: str  # human-readable


class DockerDriver:
    def available(self) -> bool:
        return shutil.which("docker") is not None

    def project_dir(self, key: str) -> Path:
        return settings.apps_data_dir / key

    def is_installed(self, key: str) -> bool:
        return (self.project_dir(key) / "docker-compose.yml").exists()

    async def _run(self, *args: str, cwd: Path | None = None, timeout: float = 120) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "timed out"
        return proc.returncode or 0, out.decode(errors="replace")

    def _compose(self) -> list[str]:
        return settings.compose_command.split()

    async def state(self, key: str) -> ContainerState:
        if not self.is_installed(key):
            return ContainerState(key, False, "not installed")
        code, out = await self._run(
            *self._compose(), "ps", "--format", "{{.Service}} {{.State}}",
            cwd=self.project_dir(key), timeout=20,
        )
        running = "running" in out.lower()
        status = out.strip().splitlines()[0] if out.strip() else "stopped"
        return ContainerState(key, running, status)

    def compose_command_for_job(self, key: str, action: str) -> list[str]:
        """Return the argv a streaming job should run for up/down/restart/pull."""
        cmd = self._compose()
        if action == "up":
            return cmd + ["up", "-d", "--remove-orphans"]
        if action == "down":
            return cmd + ["down"]
        if action == "restart":
            return cmd + ["restart"]
        if action == "pull":
            return cmd + ["pull"]
        raise ValueError(action)

    async def logs(self, key: str, tail: int = 200) -> str:
        code, out = await self._run(
            *self._compose(), "logs", "--tail", str(tail), "--no-color",
            cwd=self.project_dir(key), timeout=30,
        )
        return out


class MockDockerDriver(DockerDriver):
    def __init__(self) -> None:
        self._running: dict[str, bool] = {}

    def available(self) -> bool:
        return True

    async def state(self, key: str) -> ContainerState:
        if not self.is_installed(key):
            return ContainerState(key, False, "not installed")
        running = self._running.get(key, True)
        return ContainerState(key, running, "running (mock)" if running else "exited (mock)")

    async def logs(self, key: str, tail: int = 200) -> str:
        return f"[mock] {key} container logs\n-- no real docker on this host --"

    async def run_mock_action(self, key: str, action: str) -> None:
        self._running[key] = action in ("up", "restart")


_driver: DockerDriver | None = None


def get_docker_driver() -> DockerDriver:
    global _driver
    if _driver is None:
        _driver = MockDockerDriver() if use_mock_drivers() else DockerDriver()
    return _driver
