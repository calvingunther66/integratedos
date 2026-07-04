from __future__ import annotations

from functools import cache
from pathlib import Path

from ..config import settings


@cache
def is_raspberry_pi() -> bool:
    model = Path("/proc/device-tree/model")
    try:
        return "raspberry pi" in model.read_text(errors="ignore").lower()
    except OSError:
        return False


def use_mock_drivers() -> bool:
    return settings.mock_drivers or not is_raspberry_pi()
