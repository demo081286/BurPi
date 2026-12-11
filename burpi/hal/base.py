"""Hardware abstraction: the three kinds of things BurPi talks to.

Every driver (simulator, GPIO, SPI, 1-wire, ...) implements one of these.
The rest of BurPi never touches hardware directly, which is what makes it
possible to retrofit any brewing machine by writing a small driver.
"""

from __future__ import annotations

import threading


class Sensor:
    """A temperature sensor. ``read()`` returns degrees Celsius or ``None`` on failure."""

    kind = "sensor"

    def __init__(self, id: str, name: str):
        self.id = id
        self.name = name

    def read(self) -> float | None:  # pragma: no cover - interface
        raise NotImplementedError

    def close(self) -> None:
        pass


class Switch:
    """Something that is either on or off: a pump, a valve, a stirrer, a light."""

    def __init__(self, id: str, name: str, kind: str = "switch"):
        self.id = id
        self.name = name
        self.kind = kind
        self._on = False
        self._lock = threading.Lock()

    @property
    def is_on(self) -> bool:
        return self._on

    def set(self, on: bool) -> None:
        with self._lock:
            on = bool(on)
            if on != self._on:
                self._apply(on)
                self._on = on

    def _apply(self, on: bool) -> None:
        """Drive the hardware. Override in drivers."""

    def close(self) -> None:
        self.set(False)


class Heater:
    """A heating element with variable power 0-100 %.

    Drivers for plain SSRs turn the percentage into on/off pulses
    (time-proportional control); drivers for phase-angle controllers
    can pass the percentage straight through.
    """

    kind = "heater"

    def __init__(self, id: str, name: str, watts: float = 0.0):
        self.id = id
        self.name = name
        self.watts = float(watts)
        self._power = 0.0

    @property
    def power(self) -> float:
        return self._power

    def set_power(self, pct: float) -> None:
        pct = max(0.0, min(100.0, float(pct)))
        self._power = pct
        self._apply(pct)

    def _apply(self, pct: float) -> None:
        """Drive the hardware. Override in drivers."""

    def close(self) -> None:
        self.set_power(0.0)
