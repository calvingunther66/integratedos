"""Network drivers: Cloudflare Tunnel ingress and Tailscale.

Real drivers shell out (the ingress script via sudo, ``tailscale`` directly);
mocks keep in-memory state so the Network UI is exercisable off-device.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from dataclasses import dataclass, field

from ..config import settings
from . import use_mock_drivers


async def _run(*args: str, timeout: float = 60) -> tuple[int, str]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        return proc.returncode or 0, out.decode(errors="replace")
    except (asyncio.TimeoutError, OSError) as exc:
        return 1, str(exc)


# ---------------- Cloudflare Tunnel ingress ----------------


@dataclass
class IngressRule:
    hostname: str
    port: int


class TunnelDriver:
    SCRIPT = "/opt/integratedos/deploy/cloudflared-ingress.sh"

    def available(self) -> bool:
        return shutil.which("cloudflared") is not None

    async def list(self) -> list[IngressRule]:
        code, out = await _run("sudo", "-n", "bash", self.SCRIPT, "list")
        if code != 0:
            raise RuntimeError(out.strip()[:300] or "ingress list failed")
        rules = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                rules.append(IngressRule(parts[0], int(parts[1])))
        return rules

    async def add(self, hostname: str, port: int) -> str:
        code, out = await _run("sudo", "-n", "bash", self.SCRIPT, "add", hostname, str(port), timeout=120)
        if code != 0:
            raise RuntimeError(out.strip()[:300] or "ingress add failed")
        return out

    async def remove(self, hostname: str) -> str:
        code, out = await _run("sudo", "-n", "bash", self.SCRIPT, "remove", hostname, timeout=120)
        if code != 0:
            raise RuntimeError(out.strip()[:300] or "ingress remove failed")
        return out


class MockTunnelDriver(TunnelDriver):
    def __init__(self) -> None:
        self._rules = [IngressRule("system.calvingunther.com", 8420)]

    def available(self) -> bool:
        return True

    async def list(self) -> list[IngressRule]:
        return list(self._rules)

    async def add(self, hostname: str, port: int) -> str:
        if any(r.hostname == hostname for r in self._rules):
            raise RuntimeError(f"{hostname} already configured")
        self._rules.append(IngressRule(hostname, port))
        return f"[mock] added {hostname} -> :{port}"

    async def remove(self, hostname: str) -> str:
        before = len(self._rules)
        self._rules = [r for r in self._rules if r.hostname != hostname]
        if len(self._rules) == before:
            raise RuntimeError(f"{hostname} not found")
        return f"[mock] removed {hostname}"


# ---------------- Tailscale ----------------


@dataclass
class TailscaleState:
    installed: bool
    running: bool = False
    ip: str = ""
    hostname: str = ""
    peers: list[dict] = field(default_factory=list)


class TailscaleDriver:
    def available(self) -> bool:
        return shutil.which("tailscale") is not None

    async def status(self) -> TailscaleState:
        if not self.available():
            return TailscaleState(installed=False)
        code, out = await _run("tailscale", "status", "--json", timeout=10)
        if code != 0:
            return TailscaleState(installed=True, running=False)
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            return TailscaleState(installed=True, running=False)
        self_info = data.get("Self") or {}
        ips = self_info.get("TailscaleIPs") or []
        peers = [
            {
                "hostname": p.get("HostName", "?"),
                "ip": (p.get("TailscaleIPs") or [""])[0],
                "os": p.get("OS", ""),
                "online": bool(p.get("Online")),
            }
            for p in (data.get("Peer") or {}).values()
        ]
        return TailscaleState(
            installed=True,
            running=data.get("BackendState") == "Running",
            ip=ips[0] if ips else "",
            hostname=self_info.get("HostName", ""),
            peers=sorted(peers, key=lambda p: (not p["online"], p["hostname"])),
        )

    def up_command(self) -> list[str]:
        # Streamed as a job: prints the login URL for first-time auth.
        return ["sudo", "-n", "tailscale", "up"]

    def down_command(self) -> list[str]:
        return ["sudo", "-n", "tailscale", "down"]


class MockTailscaleDriver(TailscaleDriver):
    def __init__(self) -> None:
        self._running = False

    def available(self) -> bool:
        return True

    async def status(self) -> TailscaleState:
        return TailscaleState(
            installed=True,
            running=self._running,
            ip="100.100.1.2" if self._running else "",
            hostname="integratedos-pi",
            peers=(
                [{"hostname": "laptop", "ip": "100.100.1.3", "os": "macOS", "online": True}]
                if self._running
                else []
            ),
        )

    def up_command(self) -> list[str]:
        self._running = True
        return ["echo", "[mock] tailscale up — visit https://login.tailscale.com/a/mock to authenticate"]

    def down_command(self) -> list[str]:
        self._running = False
        return ["echo", "[mock] tailscale down"]


_tunnel: TunnelDriver | None = None
_tailscale: TailscaleDriver | None = None


def get_tunnel_driver() -> TunnelDriver:
    global _tunnel
    if _tunnel is None:
        _tunnel = MockTunnelDriver() if use_mock_drivers() else TunnelDriver()
    return _tunnel


def get_tailscale_driver() -> TailscaleDriver:
    global _tailscale
    if _tailscale is None:
        _tailscale = MockTailscaleDriver() if use_mock_drivers() else TailscaleDriver()
    return _tailscale
