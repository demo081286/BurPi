"""Safety watchdog. Runs every control tick, independent of the UI and the brew session.

Any fault locks the kettle's heaters off until the brewer acknowledges it
*and* the cause is gone. Faults are reported as codes so the UI can explain
them in the brewer's language.

Software is not a substitute for proper electrical safety: always use an RCD
(residual current device), correctly rated SSRs with heat sinks, and a thermal cut-out
in series with the elements. See docs/hardware.md.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .control.kettle import Kettle


@dataclass
class Fault:
    code: str
    kettle: str
    params: dict = field(default_factory=dict)
    since: float = field(default_factory=time.time)
    condition_active: bool = True

    def to_dict(self) -> dict:
        return {"code": self.code, "kettle": self.kettle, "params": self.params,
                "since": self.since, "condition_active": self.condition_active}


@dataclass
class _KettleWatch:
    no_reading_s: float = 0.0
    hot_s: float = 0.0
    hot_start_temp: float | None = None


class Safety:
    def __init__(self, cfg: dict | None = None):
        cfg = cfg or {}
        self.sensor_grace_s = cfg.get("sensor_grace_s", 3.0)
        self.no_rise_window_s = cfg.get("no_rise_window_s", 600.0)
        self.no_rise_min_c = cfg.get("no_rise_min_c", 1.0)
        self.no_rise_power_pct = cfg.get("no_rise_power_pct", 80.0)
        self.faults: dict[tuple[str, str], Fault] = {}
        self._watch: dict[str, _KettleWatch] = {}
        self.on_fault = None  # callback(Fault)

    def _raise(self, code: str, kettle: Kettle, **params) -> None:
        key = (kettle.id, code)
        f = self.faults.get(key)
        if f is None:
            f = Fault(code, kettle.id, params)
            self.faults[key] = f
            if self.on_fault:
                self.on_fault(f)
        f.condition_active = True
        f.params.update(params)

    def _clear_condition(self, code: str, kettle: Kettle) -> None:
        f = self.faults.get((kettle.id, code))
        if f is not None:
            f.condition_active = False

    def check(self, kettle: Kettle, dt: float) -> None:
        w = self._watch.setdefault(kettle.id, _KettleWatch())
        t = kettle.temp

        # 1. Sensor missing or implausible
        if t is None:
            w.no_reading_s += dt
            if w.no_reading_s >= self.sensor_grace_s:
                self._raise("sensor_fault", kettle)
        elif t < -20.0 or t > 150.0:
            self._raise("sensor_fault", kettle, value=round(t, 1))
        else:
            w.no_reading_s = 0.0
            self._clear_condition("sensor_fault", kettle)

        # 2. Over temperature
        if t is not None and t > kettle.max_temp_c:
            self._raise("over_temp", kettle, value=round(t, 1), limit=kettle.max_temp_c)
        elif t is not None:
            self._clear_condition("over_temp", kettle)

        # 3. Heating hard but temperature doesn't rise: dry fire, broken element,
        #    sensor out of the liquid, or a tripped breaker.
        heating_hard = kettle.output >= self.no_rise_power_pct and not kettle.locked
        if t is not None and heating_hard and t < kettle.boil_detect_c - 1.0:
            if w.hot_start_temp is None:
                w.hot_start_temp = t
                w.hot_s = 0.0
            w.hot_s += dt
            if w.hot_s >= self.no_rise_window_s:
                rise = t - w.hot_start_temp
                if rise < self.no_rise_min_c:
                    self._raise("no_temp_rise", kettle, rise=round(rise, 2),
                                minutes=round(self.no_rise_window_s / 60))
                w.hot_start_temp = t
                w.hot_s = 0.0
        else:
            w.hot_start_temp = None
            w.hot_s = 0.0

        kettle.locked = any(f.kettle == kettle.id for f in self.faults.values())

    def acknowledge(self) -> list[str]:
        """Clear every fault whose cause is gone. Returns codes that are still active."""
        for key, f in list(self.faults.items()):
            if f.code == "no_temp_rise":
                f.condition_active = False
            if not f.condition_active:
                del self.faults[key]
        for w in self._watch.values():
            w.hot_start_temp = None
            w.hot_s = 0.0
        return [f.code for f in self.faults.values()]

    def snapshot(self) -> list[dict]:
        return [f.to_dict() for f in self.faults.values()]
