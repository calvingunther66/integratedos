"""OpenClaw driver: install state, gateway health, service control.

OpenClaw (https://openclaw.ai) is a self-hosted personal AI assistant
gateway. It is installed on demand from the UI via deploy/openclaw-setup.sh
(sudo-gated, streamed as a job) and runs as the ``openclaw.service`` systemd
unit under the service user, so its config lives in the service user's home
(``~/.openclaw/openclaw.json``) where the backend can read and write it
directly. The mock driver keeps in-memory state so the whole UI is
exercisable off-Pi.
"""

from __future__ import annotations

import asyncio
import re
import shutil

import httpx

from ..config import settings
from . import use_mock_drivers


async def _run(*args: str, timeout: float = 30) -> tuple[int, str]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        return proc.returncode or 0, out.decode(errors="replace")
    except (asyncio.TimeoutError, OSError) as exc:
        return 1, str(exc)


# OpenClaw requires Node 22.19+, 23.11+, or 24+.
_NODE_MIN = {22: 19, 23: 11}


def node_supported(version: str) -> bool:
    m = re.match(r"v?(\d+)\.(\d+)", version.strip())
    if not m:
        return False
    major, minor = int(m.group(1)), int(m.group(2))
    if major >= 24:
        return True
    return minor >= _NODE_MIN.get(major, 10**6)


class OpenClawDriver:
    SETUP = "/opt/integratedos/deploy/openclaw-setup.sh"

    def installed(self) -> bool:
        return shutil.which(settings.openclaw_bin) is not None

    async def version(self) -> str | None:
        code, out = await _run(settings.openclaw_bin, "--version", timeout=20)
        if code != 0 or not out.strip():
            return None
        return out.strip().splitlines()[0][:80]

    async def node_info(self) -> tuple[str, bool]:
        """Return (node version string, is supported by OpenClaw)."""
        if shutil.which("node") is None:
            return "not installed", False
        code, out = await _run("node", "--version", timeout=10)
        ver = out.strip()
        if code != 0 or not ver:
            return "unknown", False
        return ver, node_supported(ver)

    async def gateway_online(self) -> bool:
        """Any HTTP response from the gateway port counts as up."""
        try:
            async with httpx.AsyncClient(timeout=2) as client:
                await client.get(f"http://127.0.0.1:{settings.openclaw_gateway_port}/")
            return True
        except httpx.HTTPError:
            return False

    async def service_enabled(self) -> bool:
        code, out = await _run("systemctl", "is-enabled", "openclaw.service", timeout=10)
        return out.strip() == "enabled"

    # Install/update/uninstall run as streamed jobs through the sudo-gated
    # setup script (see deploy/sudoers.d-integratedos).
    def install_command(self, port: int) -> list[str]:
        return ["sudo", "-n", "bash", self.SETUP, "install", str(port)]

    def update_command(self) -> list[str]:
        return ["sudo", "-n", "bash", self.SETUP, "update"]

    def uninstall_command(self) -> list[str]:
        return ["sudo", "-n", "bash", self.SETUP, "uninstall"]

    async def set_enabled(self, enabled: bool) -> tuple[int, str]:
        verb = "enable" if enabled else "disable"
        return await _run("sudo", "-n", "bash", self.SETUP, verb, timeout=60)


class MockOpenClawDriver(OpenClawDriver):
    def __init__(self) -> None:
        self._installed = False
        self._enabled = False

    def installed(self) -> bool:
        return self._installed

    async def version(self) -> str | None:
        return "2026.1.0 (mock)" if self._installed else None

    async def node_info(self) -> tuple[str, bool]:
        return "v22.19.0 (mock)", True

    async def gateway_online(self) -> bool:
        return False

    async def service_enabled(self) -> bool:
        return self._enabled

    def install_command(self, port: int) -> list[str]:
        self._installed = True
        return ["echo", f"[mock] installed OpenClaw gateway (openclaw.service, port {port})"]

    def update_command(self) -> list[str]:
        return ["echo", "[mock] updated OpenClaw to the latest release"]

    def uninstall_command(self) -> list[str]:
        self._installed = False
        self._enabled = False
        return ["echo", "[mock] uninstalled OpenClaw (config kept in ~/.openclaw)"]

    async def set_enabled(self, enabled: bool) -> tuple[int, str]:
        self._enabled = enabled
        return 0, f"[mock] openclaw.service {'enabled' if enabled else 'disabled'}"


_driver: OpenClawDriver | None = None


def get_openclaw_driver() -> OpenClawDriver:
    global _driver
    if _driver is None:
        _driver = MockOpenClawDriver() if use_mock_drivers() else OpenClawDriver()
    return _driver
