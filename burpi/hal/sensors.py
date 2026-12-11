"""Real temperature sensor drivers.

* ``ds18b20``  - the classic 1-wire probe, read through the Linux kernel driver.
* ``max31865`` - PT100/PT1000 RTD amplifier on SPI (Adafruit, generic boards).
  This is what you want for a Braumeister, which has a PT1000 in the kettle.

Both read in a background thread so a slow or hung bus never blocks the
control loop; ``read()`` returns ``None`` when the value is missing or stale,
and the safety layer turns that into a fault.
"""

from __future__ import annotations

import glob
import logging
import math
import os
import threading
import time

from .base import Sensor

log = logging.getLogger(__name__)


class PolledSensor(Sensor):
    """Runs ``_measure()`` in a thread and caches the result."""

    def __init__(self, id: str, name: str, interval_s: float = 1.0, stale_s: float = 6.0):
        super().__init__(id, name)
        self.interval_s = interval_s
        self.stale_s = stale_s
        self._value: float | None = None
        self._stamp = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"sensor-{id}", daemon=True)
        self._thread.start()

    def _measure(self) -> float | None:  # pragma: no cover - interface
        raise NotImplementedError

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                v = self._measure()
                if v is not None:
                    self._value = v
                    self._stamp = time.monotonic()
            except Exception as exc:  # pragma: no cover - hardware path
                log.warning("Sensor %s read failed: %s", self.id, exc)
            self._stop.wait(self.interval_s)

    def read(self) -> float | None:
        if self._value is None or time.monotonic() - self._stamp > self.stale_s:
            return None
        return self._value

    def close(self) -> None:
        self._stop.set()


class DS18B20(PolledSensor):
    BASE = "/sys/bus/w1/devices"

    def __init__(self, id: str, name: str, address: str = "", offset_c: float = 0.0, **kw):
        self.address = address
        self.offset_c = offset_c
        super().__init__(id, name, **kw)

    @classmethod
    def discover(cls) -> list[str]:
        return [os.path.basename(p) for p in glob.glob(os.path.join(cls.BASE, "28-*"))]

    def _measure(self) -> float | None:
        path = os.path.join(self.BASE, self.address, "temperature")
        with open(path) as f:
            raw = f.read().strip()
        if not raw:
            return None
        value = int(raw) / 1000.0
        if value == 85.0:  # power-on reset value, not a real reading
            return None
        return value + self.offset_c


# Callendar-Van Dusen coefficients (IEC 60751)
_A = 3.9083e-3
_B = -5.775e-7


def rtd_resistance_to_c(resistance: float, r0: float) -> float:
    """Convert RTD resistance to temperature. Exact for T >= 0 C, close approximation below."""
    z1 = -_A
    z2 = _A * _A - 4 * _B
    z3 = 4 * _B / r0
    z4 = 2 * _B
    t = (z1 + math.sqrt(z2 + z3 * resistance)) / z4
    if t >= 0:
        return t
    # Below 0 C: polynomial fit on R/R0 * 100 (accurate to ~0.01 C down to -60 C)
    rpoly = resistance / r0 * 100.0
    return (-242.02 + 2.2228 * rpoly + 2.5859e-3 * rpoly ** 2
            - 4.8260e-6 * rpoly ** 3 - 2.8183e-8 * rpoly ** 4 + 1.5243e-10 * rpoly ** 5)


class MAX31865(PolledSensor):
    """PT100/PT1000 via MAX31865 on SPI.

    For PT1000 use ``rtd_nominal = 1000`` and the board's reference resistor
    (4300 ohm on Adafruit's PT1000 board, 430 ohm on the PT100 board).
    """

    REG_CONFIG = 0x00
    REG_RTD_MSB = 0x01
    REG_FAULT = 0x07

    def __init__(self, id: str, name: str, spi_bus: int = 0, spi_device: int = 0,
                 rtd_nominal: float = 1000.0, ref_resistor: float = 4300.0,
                 wires: int = 2, mains_hz: int = 50, offset_c: float = 0.0, **kw):
        import spidev  # noqa: PLC0415 - optional dependency

        self.rtd_nominal = rtd_nominal
        self.ref_resistor = ref_resistor
        self.offset_c = offset_c
        self._spi = spidev.SpiDev()
        self._spi.open(spi_bus, spi_device)
        self._spi.max_speed_hz = 500_000
        self._spi.mode = 1
        config = 0x80 | 0x40  # VBIAS on, automatic conversion
        if wires == 3:
            config |= 0x10
        if mains_hz == 50:
            config |= 0x01
        self._config = config
        self._write(self.REG_CONFIG, config | 0x02)  # also clear faults
        super().__init__(id, name, **kw)

    def _write(self, reg: int, value: int) -> None:
        self._spi.xfer2([0x80 | reg, value & 0xFF])

    def _read(self, reg: int, n: int) -> list[int]:
        return self._spi.xfer2([reg] + [0] * n)[1:]

    def _measure(self) -> float | None:
        msb, lsb = self._read(self.REG_RTD_MSB, 2)
        raw = (msb << 8) | lsb
        if raw & 0x01:  # fault bit
            fault = self._read(self.REG_FAULT, 1)[0]
            log.warning("MAX31865 %s fault 0x%02x (open or shorted RTD?)", self.id, fault)
            self._write(self.REG_CONFIG, self._config | 0x02)
            return None
        resistance = (raw >> 1) / 32768.0 * self.ref_resistor
        return rtd_resistance_to_c(resistance, self.rtd_nominal) + self.offset_c

    def close(self) -> None:
        super().close()
        try:
            self._spi.close()
        except Exception:  # pragma: no cover
            pass
