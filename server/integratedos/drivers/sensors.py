"""Hardware sensor driver: 1-Wire (DS18B20), SoC temperature, and I²C sensors.

The real driver reads what the Pi actually exposes — 1-Wire devices under
``/sys/bus/w1``, the SoC thermal zone, and (best-effort) I²C chips via optional
libraries. Anything it can't read returns ``None`` rather than raising, so a
missing chip degrades to "no reading" instead of breaking the sampler.

The mock synthesises smooth, plausible values per channel so the whole sensor
dashboard — cards, history sparklines, add/remove — works with no hardware.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from pathlib import Path

from . import use_mock_drivers

# Known sensor kinds and the channels each can produce, with default units.
SENSOR_KINDS: dict[str, dict] = {
    "cpu_temp": {"label": "SoC temperature", "channels": {"temperature": "°C"}, "needs_address": False},
    "ds18b20": {"label": "DS18B20 (1-Wire)", "channels": {"temperature": "°C"}, "needs_address": True},
    "bme280": {"label": "BME280 (I²C)", "channels": {"temperature": "°C", "humidity": "%", "pressure": "hPa"}, "needs_address": True},
    "dht22": {"label": "DHT22", "channels": {"temperature": "°C", "humidity": "%"}, "needs_address": True},
    "mock": {"label": "Mock sensor", "channels": {"value": ""}, "needs_address": False},
}


@dataclass
class Discovered:
    kind: str
    address: str
    label: str


class SensorDriver:
    def available(self) -> bool:
        return Path("/sys/bus/w1/devices").exists() or Path("/sys/class/thermal").exists()

    def discover(self) -> list[Discovered]:
        found: list[Discovered] = []
        # SoC thermal zone is always a good default.
        if Path("/sys/class/thermal").glob("thermal_zone*"):
            found.append(Discovered("cpu_temp", "", "SoC temperature"))
        # 1-Wire devices (DS18B20 ids start with 28-).
        w1 = Path("/sys/bus/w1/devices")
        if w1.exists():
            for dev in sorted(w1.glob("28-*")):
                found.append(Discovered("ds18b20", dev.name, f"DS18B20 {dev.name}"))
        return found

    def _read_cpu_temp(self) -> float | None:
        for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
            try:
                return round(int((zone / "temp").read_text().strip()) / 1000.0, 2)
            except (OSError, ValueError):
                continue
        return None

    def _read_ds18b20(self, address: str) -> float | None:
        path = Path("/sys/bus/w1/devices") / address / "w1_slave"
        try:
            text = path.read_text()
        except OSError:
            return None
        # Format: "... YES\n... t=23456"
        if "YES" not in text or "t=" not in text:
            return None
        try:
            milli = int(text.rsplit("t=", 1)[1].strip())
            return round(milli / 1000.0, 2)
        except (ValueError, IndexError):
            return None

    def read(self, kind: str, address: str, channel: str) -> float | None:
        """Return the current value for one sensor channel, or None."""
        if kind == "cpu_temp":
            return self._read_cpu_temp()
        if kind == "ds18b20":
            return self._read_ds18b20(address)
        # I²C sensors (bme280/dht22) need vendor libs + wiring; best-effort only.
        if kind in ("bme280", "dht22"):
            return None  # real I²C read requires optional deps + hardware
        return None


class MockSensorDriver(SensorDriver):
    def available(self) -> bool:
        return True

    def discover(self) -> list[Discovered]:
        return [
            Discovered("cpu_temp", "", "SoC temperature (mock)"),
            Discovered("ds18b20", "28-00000a1b2c3d", "DS18B20 28-00000a1b2c3d (mock)"),
            Discovered("bme280", "0x76", "BME280 @ 0x76 (mock)"),
        ]

    def read(self, kind: str, address: str, channel: str) -> float | None:
        # Smooth wandering value: a slow sine per (kind,address,channel) + jitter.
        seed = abs(hash((kind, address, channel))) % 1000
        phase = time.time() / 120.0 + seed
        base, span, jitter = _CHANNEL_SHAPE.get(channel, (50.0, 20.0, 0.5))
        val = base + span * math.sin(phase) + random.uniform(-jitter, jitter)
        return round(val, 2)


# (center, half-amplitude, jitter) per channel for believable mock traces.
_CHANNEL_SHAPE: dict[str, tuple[float, float, float]] = {
    "temperature": (23.0, 4.0, 0.3),
    "humidity": (45.0, 12.0, 0.8),
    "pressure": (1013.0, 6.0, 0.4),
    "value": (50.0, 20.0, 1.0),
}


_driver: SensorDriver | None = None


def get_sensor_driver() -> SensorDriver:
    global _driver
    if _driver is None:
        _driver = MockSensorDriver() if use_mock_drivers() else SensorDriver()
    return _driver
