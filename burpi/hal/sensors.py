"""Real temperature sensor drivers.

* ``ds18b20``  - the classic 1-wire probe, read through the Linux kernel driver.
* ``max31865`` - PT100/PT1000 RTD amplifier on SPI (Adafruit, generic boards).
  This is what you want for a Braumeister, which has a PT1000 in the kettle.
* ``ntc``      - NTC thermistor (the stock probe of many budget all-in-one brewers)
  in a voltage divider, read by an ADS1115 ADC on I2C.

All of them read in a background thread so a slow or hung bus never blocks the
control loop; ``read()`` returns ``None`` when the value is missing or stale,
and the safety layer turns that into a fault.
"""

from __future__ import annotations

import fcntl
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


# --- NTC thermistor via ADS1115 ----------------------------------------------------

def ntc_resistance(volts: float, supply_v: float, series_resistor: float) -> float | None:
    """Thermistor resistance from the divider voltage, or None for an open or shorted probe.

    Divider: supply -> series resistor -> (ADC input) -> NTC -> GND.
    """
    if supply_v <= 0 or not 0.01 * supply_v < volts < 0.99 * supply_v:
        return None
    return series_resistor * volts / (supply_v - volts)


def ntc_to_c(resistance: float, r25: float, beta: float,
             steinhart: tuple[float, float, float] | None = None) -> float:
    """Thermistor resistance to degrees C, with the B equation or Steinhart-Hart (a, b, c)."""
    ln_r = math.log(resistance)
    if steinhart:
        a, b, c = steinhart
        inv_t = a + b * ln_r + c * ln_r ** 3
    else:
        inv_t = 1.0 / 298.15 + (ln_r - math.log(r25)) / beta
    return 1.0 / inv_t - 273.15


class I2CDevice:
    """Raw I2C access through /dev/i2c-N (standard library only)."""

    I2C_SLAVE = 0x0703

    def __init__(self, bus: int, address: int):
        self._fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
        try:
            fcntl.ioctl(self._fd, self.I2C_SLAVE, address)
        except OSError:
            os.close(self._fd)
            raise

    def write(self, data: bytes) -> None:
        os.write(self._fd, data)

    def read(self, n: int) -> bytes:
        return os.read(self._fd, n)

    def close(self) -> None:
        os.close(self._fd)


# One lock per ADS1115: sensors on different channels of the same chip must not start
# conversions over each other.
_adc_locks: dict[tuple[int, int], threading.Lock] = {}
_adc_locks_guard = threading.Lock()


def _adc_lock(bus: int, address: int) -> threading.Lock:
    with _adc_locks_guard:
        return _adc_locks.setdefault((bus, address), threading.Lock())


class ADS1115NTC(PolledSensor):
    """NTC thermistor in a voltage divider, read by an ADS1115 (16-bit ADC on I2C).

    Wire the divider from the same 3.3 V rail that powers the ADS1115:
    3.3 V -> ``series_resistor`` -> AINx -> thermistor -> GND.
    Common probes are 10 kOhm (B 3950 or 3435), 50 kOhm and 100 kOhm (B 3950) at 25 C;
    use a series resistor of about the same value as the thermistor.
    """

    REG_CONVERSION = 0x00
    REG_CONFIG = 0x01
    FULL_SCALE_V = 4.096  # PGA setting used below; inputs must still stay below VDD

    def __init__(self, id: str, name: str, i2c_bus: int = 1, i2c_address: int = 0x48,
                 channel: int = 0, r25: float = 10000.0, beta: float = 3950.0,
                 series_resistor: float = 10000.0, supply_v: float = 3.3,
                 steinhart: tuple[float, float, float] | list[float] | None = None,
                 offset_c: float = 0.0, device: I2CDevice | None = None, **kw):
        if channel not in (0, 1, 2, 3):
            raise ValueError("ADS1115 channel must be 0-3")
        self.channel = channel
        self.r25 = float(r25)
        self.beta = float(beta)
        self.series_resistor = float(series_resistor)
        self.supply_v = float(supply_v)
        self.steinhart = tuple(steinhart) if steinhart else None
        self.offset_c = offset_c
        self._lock = _adc_lock(i2c_bus, i2c_address)
        self._dev = device or I2CDevice(i2c_bus, i2c_address)
        super().__init__(id, name, **kw)

    def _config_word(self) -> int:
        return (0x8000                        # start a single conversion
                | (0b100 + self.channel) << 12  # AINx against GND
                | 0b001 << 9                    # PGA +-4.096 V
                | 0x0100                        # single-shot mode
                | 0b100 << 5                    # 128 samples/s
                | 0b11)                         # comparator off

    def read_volts(self) -> float | None:
        with self._lock:
            cfg = self._config_word()
            self._dev.write(bytes([self.REG_CONFIG, cfg >> 8, cfg & 0xFF]))
            for _ in range(20):  # one conversion takes ~8 ms at 128 SPS
                time.sleep(0.005)
                self._dev.write(bytes([self.REG_CONFIG]))
                if self._dev.read(2)[0] & 0x80:
                    break
            else:
                log.warning("ADS1115 %s: conversion did not finish", self.id)
                return None
            self._dev.write(bytes([self.REG_CONVERSION]))
            msb, lsb = self._dev.read(2)
        raw = (msb << 8) | lsb
        if raw & 0x8000:
            raw -= 0x10000
        return raw * self.FULL_SCALE_V / 32768.0

    def _measure(self) -> float | None:
        volts = self.read_volts()
        if volts is None:
            return None
        resistance = ntc_resistance(volts, self.supply_v, self.series_resistor)
        if resistance is None:
            log.warning("NTC %s reads %.3f V: probe open or shorted?", self.id, volts)
            return None
        return ntc_to_c(resistance, self.r25, self.beta, self.steinhart) + self.offset_c

    def close(self) -> None:
        super().close()
        try:
            self._dev.close()
        except Exception:  # pragma: no cover
            pass
