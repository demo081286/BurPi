"""The main contactor (K1): it feeds the elements and pumps only while BurPi needs them.

BurPi's output is one more condition in series with the hardware safety chain (emergency stop,
thermal cut-out, Start button). It can keep the contactor open, but it can never close it on its own.
"""

from __future__ import annotations

from ..hal.base import Switch


class MainContactor:
    CLOSE_DELAY_S = 0.5  # let the contacts settle before any element is switched on
    OPEN_DELAY_S = 3.0   # let the SSRs finish their pulse window first, so K1 rarely breaks a load

    def __init__(self, switch: Switch | None):
        self.switch = switch
        self._closed_s = 0.0
        self._idle_s = 0.0

    @property
    def ready(self) -> bool:
        """True when elements may be switched on. Always true for a brewer without a contactor."""
        return self.switch is None or (self.switch.is_on and self._closed_s >= self.CLOSE_DELAY_S)

    def update(self, wanted: bool, dt: float) -> None:
        if self.switch is None:
            return
        if self.switch.is_on:
            self._closed_s += dt
        if wanted:
            self._idle_s = 0.0
            if not self.switch.is_on:
                self._closed_s = 0.0
                self.switch.set(True)
        elif self.switch.is_on:
            self._idle_s += dt
            if self._idle_s >= self.OPEN_DELAY_S:
                self.open()

    def open(self) -> None:
        """Open at once."""
        self._closed_s = self._idle_s = 0.0
        if self.switch is not None:
            self.switch.set(False)
