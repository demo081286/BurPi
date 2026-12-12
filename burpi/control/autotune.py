"""PID autotune with a relay (Åström-Hägglund relay feedback test).

The kettle is held around the tuning temperature by switching the heaters between a high and a low
power, like a thermostat. That makes the temperature oscillate with the kettle's own natural period
``Tu``. From the size of the swing and the relay step we get the ultimate gain ``Ku``:

    Ku = 4 * d / (pi * sqrt(a**2 - h**2))

where ``d`` is half the relay step (in % power), ``a`` half the peak-to-peak swing and ``h`` the
switching hysteresis (both in °C). The gains then follow the Tyreus-Luyben PI rule
(``Kp = Ku / 3.2``, ``Ti = 2.2 * Tu``, no derivative). It is a conservative rule with little or no
overshoot, which suits slow, heavy kettles and mash rests. In a kettle model with element and mixing
lag, Ziegler-Nichols PID rules overshot mash rests by about a degree, while Tyreus-Luyben held them
within a few hundredths and landed close to the hand-tuned defaults in ``config/``.

Kettles heat much faster than they cool, so a plain 100 %/0 % relay gives a lopsided swing. Like the
autotune in many 3D-printer firmwares, the relay's middle (``bias``) is moved after every cycle so
heating and cooling take about the same time, which gives a cleaner measurement and keeps the
heaters well below full power once the kettle is warm.

Units match :class:`burpi.control.pid.PID`: output in %, error in °C, time in seconds, so ``ki`` is
%/(°C*s) and ``kd`` is %*s/°C.

This class only decides the power. The kettle and the safety layer stay in charge: a fault, an
emergency stop or any manual command ends the tune.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

KP_PER_KU = 1 / 3.2  # Tyreus-Luyben PI
TI_PER_TU = 2.2

MIN_TARGET_C = 30.0
MAX_TARGET_C = 90.0  # stay clear of boiling: the oscillation must be able to go both ways


class AutotuneError(ValueError):
    """Autotune settings that can't be used; the message is shown in the UI."""


@dataclass
class Cycle:
    period_s: float
    high_s: float
    low_s: float
    t_max: float
    t_min: float
    out_high: float
    out_low: float

    @property
    def amplitude(self) -> float:
        return (self.t_max - self.t_min) / 2.0


@dataclass
class Result:
    kp: float
    ki: float
    kd: float
    ku: float
    tu_s: float
    amplitude_c: float

    def gains(self) -> dict:
        return {"kp": self.kp, "ki": self.ki, "kd": self.kd}

    def to_dict(self) -> dict:
        return {"kp": round(self.kp, 2), "ki": round(self.ki, 5), "kd": round(self.kd, 2),
                "ku": round(self.ku, 3), "tu_s": round(self.tu_s, 1),
                "amplitude_c": round(self.amplitude_c, 3)}


def gains_from(ku: float, tu_s: float) -> tuple[float, float, float]:
    """PID gains (kp, ki, kd) in BurPi's units from the ultimate gain and period."""
    kp = KP_PER_KU * ku
    return kp, kp / (TI_PER_TU * tu_s), 0.0


@dataclass
class RelayAutotune:
    target: float
    out_max: float = 100.0
    hysteresis_c: float = 0.25
    min_cycles: int = 4          # full cycles to measure after the warm-up cycle
    max_cycles: int = 12
    tolerance: float = 0.15      # last cycles must agree on period and swing within this fraction
    max_duration_s: float = 5 * 3600.0
    max_overshoot_c: float = 5.0  # give up if the kettle runs this far above the target
    min_switch_s: float = 10.0   # ignore sensor noise right after a switch

    state: str = field(default="heating", init=False)  # heating -> tuning -> done | failed
    error: str | None = field(default=None, init=False)
    result: Result | None = field(default=None, init=False)
    cycles: list[Cycle] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        if not MIN_TARGET_C <= self.target <= MAX_TARGET_C:
            raise AutotuneError(f"Autotune temperature must be between {MIN_TARGET_C:g} and {MAX_TARGET_C:g} °C")
        if not 20.0 <= self.out_max <= 100.0:
            raise AutotuneError("Autotune power must be between 20 and 100 %")
        self.elapsed_s = 0.0
        self._bias = self._d = self.out_max / 2.0
        self._heating = True
        self._since_switch = 0.0
        self._t_switch_high = 0.0   # when the current/last high phase started
        self._t_switch_low: float | None = None
        self._t_max = -math.inf
        self._t_min = math.inf
        self._first_cycle = True

    # --- running ---------------------------------------------------------
    @property
    def finished(self) -> bool:
        return self.state in ("done", "failed")

    @property
    def output(self) -> float:
        return self._bias + self._d if self._heating else self._bias - self._d

    def fail(self, reason: str) -> None:
        if not self.finished:
            self.state = "failed"
            self.error = reason

    def update(self, temp: float | None, dt: float) -> float:
        """One control step. Returns the heater power in %; 0 once finished."""
        if self.finished:
            return 0.0
        self.elapsed_s += dt
        self._since_switch += dt
        if temp is None:
            self.fail("sensor")
            return 0.0
        if self.elapsed_s > self.max_duration_s:
            self.fail("timeout")
            return 0.0
        if temp > self.target + self.max_overshoot_c:
            self.fail("overshoot")
            return 0.0

        self._t_max = max(self._t_max, temp)
        self._t_min = min(self._t_min, temp)
        if self._since_switch >= self.min_switch_s:
            if self._heating and temp > self.target + self.hysteresis_c:
                self._switch_low()
            elif not self._heating and temp < self.target - self.hysteresis_c:
                self._switch_high()
        return 0.0 if self.finished else self.output

    def _switch_low(self) -> None:
        self._heating = False
        self._since_switch = 0.0
        self._t_switch_low = self.elapsed_s
        self._t_min = math.inf  # the minimum of this cycle comes after the switch
        if self.state == "heating":
            self.state = "tuning"

    def _switch_high(self) -> None:
        now = self.elapsed_s
        high_s = self._t_switch_low - self._t_switch_high
        low_s = now - self._t_switch_low
        cycle = Cycle(period_s=high_s + low_s, high_s=high_s, low_s=low_s, t_max=self._t_max,
                      t_min=self._t_min, out_high=self._bias + self._d, out_low=self._bias - self._d)
        self._heating = True
        self._since_switch = 0.0
        self._t_switch_high = now
        self._t_max = -math.inf
        if self._first_cycle:
            # The first high phase includes the heat-up: it says nothing about the period, but the
            # cooling time is still a useful first hint for the bias.
            self._first_cycle = False
            self._adapt_bias(low_s, low_s)
            return
        self.cycles.append(cycle)
        self._adapt_bias(high_s, low_s)
        self._maybe_finish()

    def _adapt_bias(self, high_s: float, low_s: float) -> None:
        if high_s + low_s <= 0:
            return
        lo, hi = 0.05 * self.out_max, 0.95 * self.out_max
        self._bias = min(hi, max(lo, self._bias + self._d * (high_s - low_s) / (high_s + low_s)))
        self._d = self._bias if self._bias <= self.out_max / 2 else self.out_max - self._bias

    def _maybe_finish(self) -> None:
        # Only cycles run with (almost) the same relay count: the bias moves until it settles.
        n = len(self.cycles)
        if n >= self.min_cycles:
            last = self.cycles[-3:]
            periods = [c.period_s for c in last]
            amps = [c.amplitude for c in last]
            steps = [c.out_high - c.out_low for c in last]
            if all(_spread(v) <= self.tolerance for v in (periods, amps, steps)):
                return self._finish(last)
        if n >= self.max_cycles:
            self._finish(self.cycles[-3:])

    def _finish(self, cycles: list[Cycle]) -> None:
        tu = sum(c.period_s for c in cycles) / len(cycles)
        a = sum(c.amplitude for c in cycles) / len(cycles)
        d = sum(c.out_high - c.out_low for c in cycles) / len(cycles) / 2.0
        h = self.hysteresis_c
        if a <= h * 1.05 or tu <= 0 or d <= 0:
            return self.fail("no_oscillation")
        ku = 4.0 * d / (math.pi * math.sqrt(a * a - h * h))
        kp, ki, kd = gains_from(ku, tu)
        self.result = Result(kp, ki, kd, ku, tu, a)
        self.state = "done"

    def snapshot(self) -> dict:
        return {
            "state": self.state,
            "target": self.target,
            "elapsed_s": round(self.elapsed_s),
            "cycles": len(self.cycles),
            "min_cycles": self.min_cycles,
            "max_cycles": self.max_cycles,
            "out_high": round(self._bias + self._d, 1),
            "out_low": round(self._bias - self._d, 1),
            "error": self.error,
            "result": self.result.to_dict() if self.result else None,
        }


def _spread(values: list[float]) -> float:
    mean = sum(values) / len(values)
    if mean == 0:
        return math.inf
    return (max(values) - min(values)) / abs(mean)
