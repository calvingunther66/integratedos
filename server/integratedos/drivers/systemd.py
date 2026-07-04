"""systemd control driver.

The real driver shells out through the narrowly-scoped sudoers grants
installed by deploy/install.sh. The mock driver keeps an in-memory service
table so the whole UI is exercisable off-Pi.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from . import use_mock_drivers


@dataclass
class UnitStatus:
    name: str
    active: str  # active | inactive | failed | ...
    sub: str
    description: str


class SystemdDriver:
    async def _run(self, *args: str, timeout: float = 30) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "timed out"
        return proc.returncode or 0, out.decode(errors="replace")

    async def list_units(self, names: set[str]) -> list[UnitStatus]:
        result = []
        for name in sorted(names):
            unit = name if name.endswith(".service") else f"{name}.service"
            code, out = await self._run(
                "systemctl", "show", unit, "--property=ActiveState,SubState,Description", "--no-pager"
            )
            props = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
            result.append(
                UnitStatus(
                    name=name,
                    active=props.get("ActiveState", "unknown"),
                    sub=props.get("SubState", "unknown"),
                    description=props.get("Description", ""),
                )
            )
        return result

    async def control(self, action: str, unit: str) -> tuple[int, str]:
        assert action in {"start", "stop", "restart"}
        return await self._run("sudo", "-n", "systemctl", action, f"{unit}.service")

    async def logs(self, unit: str, lines: int = 200) -> str:
        code, out = await self._run(
            "sudo", "-n", "journalctl", "-u", f"{unit}.service", "-n", str(lines), "--no-pager"
        )
        return out

    async def power(self, action: str) -> tuple[int, str]:
        assert action in {"reboot", "poweroff"}
        return await self._run("sudo", "-n", "systemctl", action)


class MockSystemdDriver(SystemdDriver):
    def __init__(self) -> None:
        self._state: dict[str, str] = {}

    async def list_units(self, names: set[str]) -> list[UnitStatus]:
        return [
            UnitStatus(
                name=n,
                active=self._state.get(n, "active"),
                sub="running" if self._state.get(n, "active") == "active" else "dead",
                description=f"{n} (mock)",
            )
            for n in sorted(names)
        ]

    async def control(self, action: str, unit: str) -> tuple[int, str]:
        self._state[unit] = "inactive" if action == "stop" else "active"
        return 0, f"mock: {action} {unit}"

    async def logs(self, unit: str, lines: int = 200) -> str:
        return f"mock journal for {unit}.service\n-- no entries --"

    async def power(self, action: str) -> tuple[int, str]:
        return 0, f"mock: {action} (ignored off-Pi)"


_driver: SystemdDriver | None = None


def get_systemd_driver() -> SystemdDriver:
    global _driver
    if _driver is None:
        _driver = MockSystemdDriver() if use_mock_drivers() else SystemdDriver()
    return _driver
