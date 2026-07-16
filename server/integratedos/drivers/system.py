"""System stats collection (psutil + Pi thermal sensors)."""

from __future__ import annotations

import time
from pathlib import Path

import psutil

_last_net: tuple[float, int, int] | None = None


def prime() -> None:
    """Prime psutil's delta-based counters once at startup.

    cpu_percent(interval=None) — global and per-process — returns 0.0 on its
    first call; sweeping them here means the first real snapshot already has
    meaningful numbers.
    """
    psutil.cpu_percent(interval=None)
    psutil.cpu_percent(interval=None, percpu=True)
    for _ in psutil.process_iter(["cpu_percent"]):
        pass


def cpu_temperature() -> float | None:
    """SoC temperature in Celsius, or None when unavailable."""
    for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        try:
            return int((zone / "temp").read_text().strip()) / 1000.0
        except (OSError, ValueError):
            continue
    return None


def snapshot() -> dict:
    global _last_net

    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    now = time.monotonic()

    rx_rate = tx_rate = 0.0
    if _last_net is not None:
        dt = now - _last_net[0]
        if dt > 0:
            rx_rate = max(0.0, (net.bytes_recv - _last_net[1]) / dt)
            tx_rate = max(0.0, (net.bytes_sent - _last_net[2]) / dt)
    _last_net = (now, net.bytes_recv, net.bytes_sent)

    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "cpu_per_core": psutil.cpu_percent(interval=None, percpu=True),
        "cpu_freq_mhz": (psutil.cpu_freq().current if psutil.cpu_freq() else None),
        "load_avg": list(psutil.getloadavg()),
        "temperature_c": cpu_temperature(),
        "memory": {"total": vm.total, "used": vm.used, "percent": vm.percent},
        "swap": {
            "total": psutil.swap_memory().total,
            "used": psutil.swap_memory().used,
            "percent": psutil.swap_memory().percent,
        },
        "disk": {"total": disk.total, "used": disk.used, "percent": disk.percent},
        "net": {
            "bytes_recv": net.bytes_recv,
            "bytes_sent": net.bytes_sent,
            "rx_rate": rx_rate,
            "tx_rate": tx_rate,
        },
        "uptime_seconds": time.time() - psutil.boot_time(),
        "timestamp": time.time(),
    }


def top_processes(limit: int = 15) -> list[dict]:
    procs = []
    for p in psutil.process_iter(["pid", "name", "username", "cpu_percent", "memory_percent"]):
        try:
            procs.append(p.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda x: (x.get("cpu_percent") or 0), reverse=True)
    return [
        {
            "pid": p["pid"],
            "name": p.get("name") or "?",
            "user": p.get("username") or "?",
            "cpu_percent": round(p.get("cpu_percent") or 0, 1),
            "memory_percent": round(p.get("memory_percent") or 0, 1),
        }
        for p in procs[:limit]
    ]
