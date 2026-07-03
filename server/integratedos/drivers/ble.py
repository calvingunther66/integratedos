"""Bluetooth Low Energy scanner.

Continuously scans for BLE advertisements and keeps the most recent
observation (RSSI, name, timestamp) per device MAC. The real driver uses
``bleak`` (BlueZ on the Pi); the mock synthesises jittering signals so the
whole tracker UI works off-device.

RSSI → distance uses the log-distance path-loss model — rough, but enough for
"immediate / near / far" like an AirTag.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from dataclasses import dataclass

from . import use_mock_drivers

# Reference RSSI at 1 m for a typical BLE device, and the environmental factor.
_TX_POWER_1M = -59.0
_PATH_LOSS_N = 2.2


def rssi_to_distance(rssi: float) -> float:
    """Approximate metres from RSSI (dBm). Clamped to a sane range."""
    if rssi >= 0:
        return 0.0
    dist = 10 ** ((_TX_POWER_1M - rssi) / (10 * _PATH_LOSS_N))
    return round(min(dist, 100.0), 1)


def proximity_band(rssi: float) -> str:
    if rssi >= -55:
        return "immediate"
    if rssi >= -75:
        return "near"
    return "far"


def normalize_mac(mac: str) -> str:
    return mac.strip().lower().replace("-", ":")


@dataclass
class Observation:
    mac: str
    name: str
    rssi: int
    last_seen: float  # epoch seconds


class BleScanner:
    def __init__(self) -> None:
        self._obs: dict[str, Observation] = {}
        self._task: asyncio.Task | None = None
        self._started = False

    def available(self) -> bool:
        try:
            import bleak  # noqa: F401
        except Exception:
            return False
        return True

    def observations(self) -> dict[str, Observation]:
        # Drop stale entries (>120s) so "nearby" reflects reality.
        now = time.time()
        return {m: o for m, o in self._obs.items() if now - o.last_seen < 120}

    async def ensure_started(self) -> None:
        if self._started:
            return
        self._started = True
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            from bleak import BleakScanner
        except Exception:
            self._started = False
            return

        def callback(device, adv) -> None:
            mac = normalize_mac(device.address)
            self._obs[mac] = Observation(
                mac=mac,
                name=(adv.local_name or getattr(device, "name", None) or ""),
                rssi=int(adv.rssi if adv.rssi is not None else -100),
                last_seen=time.time(),
            )

        while True:
            try:
                scanner = BleakScanner(detection_callback=callback)
                await scanner.start()
                await asyncio.sleep(30)
                await scanner.stop()
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)  # adapter hiccup; retry


class MockBleScanner(BleScanner):
    """Synthesises a few nearby devices plus any registered MAC on demand."""

    def __init__(self) -> None:
        super().__init__()
        self._seed = {
            "de:ad:be:ef:00:01": "Flipper Trng",
            "a4:c1:38:aa:bb:cc": "Govee_H5075",
            "7c:2f:80:12:34:56": "Someone's AirPods",
        }
        self._visible: dict[str, str] = {}

    def available(self) -> bool:
        return True

    async def ensure_started(self) -> None:
        self._started = True  # nothing to spin up

    def mock_set_visible(self, macs: dict[str, str]) -> None:
        """Make these registered MACs appear present (name by MAC)."""
        self._visible = {normalize_mac(m): n for m, n in macs.items()}

    def observations(self) -> dict[str, Observation]:
        now = time.time()
        out: dict[str, Observation] = {}
        for mac, name in {**self._seed, **self._visible}.items():
            # Stable-ish RSSI with per-second jitter so signal bars move.
            base = -48 - (hash(mac) % 30)
            rssi = int(base + random.uniform(-4, 4))
            out[normalize_mac(mac)] = Observation(mac=normalize_mac(mac), name=name, rssi=rssi, last_seen=now)
        return out


_scanner: BleScanner | None = None


def get_ble_scanner() -> BleScanner:
    global _scanner
    if _scanner is None:
        _scanner = MockBleScanner() if use_mock_drivers() else BleScanner()
    return _scanner


def generate_mac() -> str:
    """Random locally-administered, unicast MAC (bit1 set, bit0 clear)."""
    first = (random.randint(0x00, 0xFF) & 0xFE) | 0x02
    octets = [first] + [random.randint(0x00, 0xFF) for _ in range(5)]
    return ":".join(f"{o:02x}" for o in octets)
