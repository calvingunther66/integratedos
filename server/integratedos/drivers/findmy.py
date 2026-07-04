"""Apple Find My location fetching for OpenHaystack beacons (e.g. a Flipper
Zero running FindMyFlipper on Momentum firmware).

Workflow (see docs/TRACKER.md):
  Flipper broadcasts an OpenHaystack/Find My BLE beacon → nearby iPhones relay
  encrypted location reports to Apple → this driver logs into Apple (via an
  anisette server + a saved account session) and decrypts the reports with the
  beacon's private key, using the `findmy` library (malmeloo/FindMy.py).

The real driver only runs when `findmy` is installed and an account session
exists; otherwise callers get a clear "not configured" error. The mock driver
synthesises a wandering track so the whole pipeline (poll → store → map) is
exercisable off-device.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import settings
from . import use_mock_drivers


@dataclass
class LocationReport:
    ts: datetime
    lat: float
    lon: float
    accuracy: int


class FindMyError(RuntimeError):
    pass


class FindMyDriver:
    def library_available(self) -> bool:
        try:
            import findmy  # noqa: F401
        except Exception:
            return False
        return True

    def configured(self) -> bool:
        return self.library_available() and settings.findmy_account_file.exists()

    def status(self) -> dict:
        return {
            "library_available": self.library_available(),
            "account_configured": settings.findmy_account_file.exists(),
            "anisette_url": settings.findmy_anisette_url,
            "mock": False,
        }

    def fetch(self, private_key_b64: str, hours: int = 24) -> list[LocationReport]:
        if not self.library_available():
            raise FindMyError("The 'findmy' library is not installed (pip install findmy)")
        if not settings.findmy_account_file.exists():
            raise FindMyError(
                "No Apple account session — generate one (see docs/TRACKER.md) and place it at "
                f"{settings.findmy_account_file}"
            )
        # Imported lazily and used defensively: the FindMy.py surface evolves,
        # so we degrade to a clear error rather than crashing the app.
        try:
            from findmy import KeyPair  # type: ignore
            from findmy.reports import RemoteAnisetteProvider  # type: ignore
            from findmy.reports.account import AsyncAppleAccount  # type: ignore
        except Exception as exc:  # pragma: no cover - only on-device
            raise FindMyError(f"Incompatible findmy library: {exc}") from exc

        import anyio

        async def _run() -> list[LocationReport]:
            anisette = RemoteAnisetteProvider(settings.findmy_anisette_url)
            account = AsyncAppleAccount(anisette)
            account.restore(settings.findmy_account_file.read_text())
            try:
                key = KeyPair.from_b64(private_key_b64)
                since = datetime.now(timezone.utc) - timedelta(hours=hours)
                reports = await account.fetch_last_reports([key], since)
                out: list[LocationReport] = []
                for r in reports:
                    ts = getattr(r, "timestamp", None) or getattr(r, "published_at", None)
                    if ts is None:
                        continue
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    out.append(
                        LocationReport(
                            ts=ts,
                            lat=float(getattr(r, "latitude")),
                            lon=float(getattr(r, "longitude")),
                            accuracy=int(getattr(r, "horizontal_accuracy", 0) or 0),
                        )
                    )
                return out
            finally:
                await account.close()

        try:
            return anyio.from_thread.run(_run) if False else anyio.run(_run)
        except FindMyError:
            raise
        except Exception as exc:  # pragma: no cover - network/auth errors on-device
            raise FindMyError(f"Find My fetch failed: {exc}") from exc


class MockFindMyDriver(FindMyDriver):
    """Generates a plausible wandering track around a base point per key."""

    def library_available(self) -> bool:
        return True

    def configured(self) -> bool:
        return True

    def status(self) -> dict:
        return {"library_available": True, "account_configured": True, "anisette_url": "mock", "mock": True}

    def fetch(self, private_key_b64: str, hours: int = 24) -> list[LocationReport]:
        # Deterministic-ish base per key so a beacon keeps a stable neighbourhood.
        seed = sum(ord(c) for c in private_key_b64)
        rng = random.Random(seed)
        base_lat = 37.3349 + (rng.random() - 0.5) * 0.05
        base_lon = -122.0090 + (rng.random() - 0.5) * 0.05
        step = 1200  # 20 min between reports
        # Quantise to fixed buckets so repeated fetches return the SAME
        # timestamps (like Apple's real reports), making dedup work.
        now_q = int(time.time() // step) * step
        reports: list[LocationReport] = []
        lat, lon = base_lat, base_lon
        steps = max(3, hours * 3)
        for i in range(steps):
            lat += (rng.random() - 0.5) * 0.0015
            lon += (rng.random() - 0.5) * 0.0015
            ts = datetime.fromtimestamp(now_q - (steps - i) * step, tz=timezone.utc)
            reports.append(LocationReport(ts=ts, lat=round(lat, 6), lon=round(lon, 6), accuracy=rng.randint(8, 60)))
        return reports


_driver: FindMyDriver | None = None


def get_findmy_driver() -> FindMyDriver:
    global _driver
    if _driver is None:
        _driver = MockFindMyDriver() if use_mock_drivers() else FindMyDriver()
    return _driver


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))
