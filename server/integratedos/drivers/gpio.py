"""GPIO driver for the Pi 5 (libgpiod v2) with an in-memory mock for dev.

On the Pi 5 the 40-pin header lives on the RP1 chip; depending on kernel
version it shows up as gpiochip0 or gpiochip4, so we detect by label unless
INTEGRATEDOS_GPIO_CHIP is set.
"""

from __future__ import annotations

from pathlib import Path

from ..config import settings
from . import use_mock_drivers


class GpioError(RuntimeError):
    pass


class BaseGpioDriver:
    def setup(self, line: int, direction: str, initial: bool = False) -> None:
        raise NotImplementedError

    def read(self, line: int) -> bool:
        raise NotImplementedError

    def write(self, line: int, value: bool) -> None:
        raise NotImplementedError

    def release(self, line: int) -> None:
        raise NotImplementedError


class MockGpioDriver(BaseGpioDriver):
    def __init__(self) -> None:
        self._values: dict[int, bool] = {}

    def setup(self, line: int, direction: str, initial: bool = False) -> None:
        self._values.setdefault(line, initial)

    def read(self, line: int) -> bool:
        return self._values.get(line, False)

    def write(self, line: int, value: bool) -> None:
        self._values[line] = value

    def release(self, line: int) -> None:
        self._values.pop(line, None)


class LibgpiodDriver(BaseGpioDriver):
    HEADER_LABELS = ("pinctrl-rp1", "pinctrl-bcm2711", "pinctrl-bcm2835")

    def __init__(self) -> None:
        import gpiod  # provided by the "pi" extra

        self._gpiod = gpiod
        self._chip_path = self._find_chip()
        self._requests: dict[int, object] = {}

    def _find_chip(self) -> str:
        if settings.gpio_chip:
            chip = settings.gpio_chip
            return chip if chip.startswith("/") else f"/dev/{chip}"
        for dev in sorted(Path("/dev").glob("gpiochip*")):
            try:
                with self._gpiod.Chip(str(dev)) as chip:
                    if chip.get_info().label in self.HEADER_LABELS:
                        return str(dev)
            except OSError:
                continue
        raise GpioError("Could not find the GPIO header chip; set INTEGRATEDOS_GPIO_CHIP")

    def setup(self, line: int, direction: str, initial: bool = False) -> None:
        gpiod = self._gpiod
        self.release(line)
        if direction == "out":
            ls = gpiod.LineSettings(
                direction=gpiod.line.Direction.OUTPUT,
                output_value=gpiod.line.Value.ACTIVE if initial else gpiod.line.Value.INACTIVE,
            )
        else:
            ls = gpiod.LineSettings(direction=gpiod.line.Direction.INPUT)
        self._requests[line] = gpiod.request_lines(
            self._chip_path, consumer="integratedos", config={line: ls}
        )

    def read(self, line: int) -> bool:
        req = self._requests.get(line)
        if req is None:
            raise GpioError(f"Line {line} is not configured")
        return req.get_value(line) == self._gpiod.line.Value.ACTIVE

    def write(self, line: int, value: bool) -> None:
        req = self._requests.get(line)
        if req is None:
            raise GpioError(f"Line {line} is not configured")
        v = self._gpiod.line.Value.ACTIVE if value else self._gpiod.line.Value.INACTIVE
        req.set_value(line, v)

    def release(self, line: int) -> None:
        req = self._requests.pop(line, None)
        if req is not None:
            req.release()


_driver: BaseGpioDriver | None = None


def get_gpio_driver() -> BaseGpioDriver:
    global _driver
    if _driver is None:
        if use_mock_drivers():
            _driver = MockGpioDriver()
        else:
            try:
                _driver = LibgpiodDriver()
            except Exception as exc:  # missing gpiod package or chip
                raise GpioError(f"GPIO unavailable: {exc}") from exc
    return _driver
