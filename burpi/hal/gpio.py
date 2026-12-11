"""Raspberry Pi GPIO drivers for relays (pumps, valves) and SSR-driven heating elements.

Uses gpiozero, which ships with Raspberry Pi OS. Imported lazily so the rest
of BurPi runs on any computer.
"""

from __future__ import annotations

import logging
import threading
import time

from .base import Heater, Switch

log = logging.getLogger(__name__)


def _output_device(pin: int, active_high: bool):
    from gpiozero import OutputDevice  # noqa: PLC0415 - optional dependency

    return OutputDevice(pin, active_high=active_high, initial_value=False)


class GPIOSwitch(Switch):
    def __init__(self, id: str, name: str, kind: str, pin: int, active_high: bool = True):
        super().__init__(id, name, kind)
        self._dev = _output_device(pin, active_high)

    def _apply(self, on: bool) -> None:
        if on:
            self._dev.on()
        else:
            self._dev.off()

    def close(self) -> None:
        super().close()
        self._dev.close()


class GPIOHeater(Heater):
    """Heating element behind a zero-cross SSR, driven with time-proportional control.

    Within each ``window_s`` the SSR is on for ``power %`` of the window.
    A 2 s window gives 100 mains half-cycles of resolution at 50 Hz.
    The pulse thread always leaves the output off when it stops.
    """

    def __init__(self, id: str, name: str, watts: float, pin: int,
                 active_high: bool = True, window_s: float = 2.0):
        super().__init__(id, name, watts)
        self._dev = _output_device(pin, active_high)
        self.window_s = window_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"heater-{id}", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                on_time = self.window_s * self._power / 100.0
                if on_time >= self.window_s - 0.01:
                    self._dev.on()
                    self._stop.wait(self.window_s)
                elif on_time <= 0.01:
                    self._dev.off()
                    self._stop.wait(self.window_s)
                else:
                    self._dev.on()
                    self._stop.wait(on_time)
                    self._dev.off()
                    self._stop.wait(self.window_s - on_time)
        except Exception:  # pragma: no cover - hardware path
            log.exception("Heater pulse thread for %s crashed; output forced off", self.id)
        finally:
            self._dev.off()

    def close(self) -> None:
        self._power = 0.0
        self._stop.set()
        self._thread.join(timeout=self.window_s + 1)
        self._dev.off()
        self._dev.close()
        time.sleep(0)
