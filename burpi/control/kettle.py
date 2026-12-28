"""A kettle: one temperature sensor, one or more heating elements, zero or more pumps."""

from __future__ import annotations

from ..hal.base import Heater, Sensor, Switch
from .autotune import RelayAutotune
from .pid import PID

MODES = ("off", "auto", "power", "autotune")
WATER_J_PER_L_K = 4186.0   # heat capacity of a litre of water/wort
HEAT_EFFICIENCY = 0.85     # share of the element power that ends up in the wort before it's measured
RATE_WINDOW_S = 60.0       # measure the heating rate over this much full-power time


class Kettle:
    def __init__(self, cfg: dict, sensor: Sensor, heaters: list[Heater], pumps: list[Switch]):
        self.id: str = cfg["id"]
        self.name: str = cfg.get("name", self.id)
        self.volume_l: float = cfg.get("volume_l", 0.0)
        self.boil_detect_c: float = cfg.get("boil_detect_c", 98.5)
        self.max_temp_c: float = cfg.get("max_temp_c", 105.0)
        self.target_tolerance_c: float = cfg.get("target_tolerance_c", 0.3)
        self.sensor = sensor
        self.heaters = heaters
        self.pumps = pumps
        pid_cfg = cfg.get("pid", {})
        self.pid = PID(pid_cfg.get("kp", 20.0), pid_cfg.get("ki", 0.03), pid_cfg.get("kd", 0.0),
                       ramp_band=pid_cfg.get("ramp_band", 3.0))
        # Pumps stop at or above this temperature so they don't run dry or cavitate at the boil
        # (the stock Braumeister controller does the same). None = no limit.
        pump_max = cfg.get("pump_max_c")
        self.pump_max_c: float | None = None if pump_max in (None, 0, "") else float(pump_max)
        cycle = cfg.get("pump_cycle") or {}
        self.pump_cycle_on_s: float = float(cycle.get("on_s", 0) or 0)
        self.pump_cycle_off_s: float = float(cycle.get("off_s", 0) or 0)

        self.mode = "off"
        self.target: float | None = None
        self.manual_power = 0.0
        self.pumps_wanted = False
        self.pump_cycle_enabled = False  # the session turns this on during rests
        self.temp: float | None = None
        self.output = 0.0
        self.locked = False  # set by the safety layer
        self.power_ready = True  # False while the main contactor is open
        self.autotune: RelayAutotune | None = None  # the running or last finished autotune
        self._cycle_t = 0.0
        self._pump_rest = False
        self._applied_pump_state: bool | None = None
        self.pumps_hot = False  # pumps held off by pump_max_c
        self.measured_rate: float | None = None  # °C/s at full power, learned while heating
        self._rate_t = 0.0
        self._rate_from: float | None = None

    # --- commands -------------------------------------------------------
    def _end_autotune(self) -> None:
        if self.mode == "autotune" and self.autotune:
            self.autotune.fail("cancelled")

    def start_autotune(self, target: float, power: float = 100.0) -> None:
        self.autotune = RelayAutotune(float(target), out_max=float(power))
        self.pid.reset()
        self.mode = "autotune"
        self.target = float(target)

    def set_auto(self, target: float) -> None:
        self._end_autotune()
        if self.mode != "auto":
            self.pid.reset()
        self.mode = "auto"
        self.target = float(target)

    def set_power(self, pct: float) -> None:
        self._end_autotune()
        self.mode = "power"
        self.manual_power = max(0.0, min(100.0, float(pct)))

    def set_off(self) -> None:
        self._end_autotune()
        self.mode = "off"
        self.pid.reset()

    def set_pumps(self, on: bool, cycle: bool = False) -> None:
        if on and not self.pumps_wanted:
            self._cycle_t = 0.0
        self.pumps_wanted = bool(on)
        self.pump_cycle_enabled = bool(cycle)

    def at_target(self) -> bool:
        return (self.temp is not None and self.target is not None
                and self.temp >= self.target - self.target_tolerance_c)

    def is_boiling(self) -> bool:
        return self.temp is not None and self.temp >= self.boil_detect_c

    @property
    def total_watts(self) -> float:
        return sum(h.watts for h in self.heaters)

    def needs_mains(self) -> bool:
        """Heating (also while it only holds a temperature) or pumping: the main contactor must be closed."""
        if self.mode in ("auto", "autotune") or (self.mode == "power" and self.manual_power > 0):
            return True
        return self.pumps_wanted or any(p.is_on for p in self.pumps)

    # --- control loop ---------------------------------------------------
    def read(self) -> float | None:
        self.temp = self.sensor.read()
        return self.temp

    def control(self, dt: float) -> None:
        out = 0.0
        if not self.locked and self.temp is not None:
            if not self.power_ready:
                pass  # elements stay off until the main contactor has closed
            elif self.mode == "auto" and self.target is not None:
                out = self.pid.update(self.target, self.temp, dt)
            elif self.mode == "power":
                out = self.manual_power
            elif self.mode == "autotune" and self.autotune:
                out = self.autotune.update(self.temp, dt)
        elif self.mode == "autotune" and self.autotune:
            self.autotune.fail("fault" if self.locked else "sensor")
        self.output = out
        for h in self.heaters:
            h.set_power(out)
        self._learn_heat_rate(dt)
        self._control_pumps(dt)

    # --- heating time estimate ---------------------------------------------
    def _learn_heat_rate(self, dt: float) -> None:
        """Measure how fast this kettle heats at (nearly) full power, for time estimates."""
        if self.output < 95 or self.temp is None or self.temp > self.boil_detect_c - 2:
            self._rate_from = None
            return
        if self._rate_from is None:
            self._rate_from, self._rate_t = self.temp, 0.0
            return
        self._rate_t += dt
        if self._rate_t >= RATE_WINDOW_S:
            rate = (self.temp - self._rate_from) / self._rate_t
            if rate > 0:
                self.measured_rate = rate if self.measured_rate is None else 0.7 * self.measured_rate + 0.3 * rate
            self._rate_from, self._rate_t = self.temp, 0.0

    def heat_rate(self) -> float | None:
        """°C per second at full power: measured if known, else from the element watts and volume."""
        if self.measured_rate:
            return self.measured_rate
        if self.total_watts > 0 and self.volume_l > 0:
            return self.total_watts * HEAT_EFFICIENCY / (self.volume_l * WATER_J_PER_L_K)
        return None

    def heat_time_s(self, from_c: float | None, to_c: float | None) -> float:
        rate = self.heat_rate()
        if from_c is None or to_c is None or not rate or to_c <= from_c:
            return 0.0
        return (to_c - from_c) / rate

    PUMP_HOT_HYSTERESIS_C = 2.0

    def _control_pumps(self, dt: float) -> None:
        if self.pump_max_c is not None and self.temp is not None:
            if self.temp >= self.pump_max_c:
                self.pumps_hot = True
            elif self.temp < self.pump_max_c - self.PUMP_HOT_HYSTERESIS_C:
                self.pumps_hot = False
        else:
            self.pumps_hot = False
        if self.pumps_hot:
            # Every tick, so a pump switched on by hand from the UI is stopped as well.
            for p in self.pumps:
                if p.is_on:
                    p.set(False)
            self._applied_pump_state = None  # back to the wanted state once it has cooled
            return
        cycling = (self.pumps_wanted and self.pump_cycle_enabled
                   and self.pump_cycle_on_s > 0 and self.pump_cycle_off_s > 0)
        if cycling:
            self._cycle_t += dt
            period = self.pump_cycle_on_s + self.pump_cycle_off_s
            self._pump_rest = (self._cycle_t % period) >= self.pump_cycle_on_s
        else:
            self._pump_rest = False
        desired = self.pumps_wanted and not self._pump_rest
        # Only drive the pumps when the wanted state changes, so a manual toggle
        # of a single pump from the UI is respected until the next change.
        if desired != self._applied_pump_state:
            for p in self.pumps:
                p.set(desired)
            self._applied_pump_state = desired

    def force_pumps(self, on: bool) -> None:
        self.pumps_wanted = on
        self._applied_pump_state = None

    def all_off(self) -> None:
        self.set_off()
        self.pumps_wanted = False
        self.pump_cycle_enabled = False
        self.output = 0.0
        for h in self.heaters:
            h.set_power(0.0)
        for p in self.pumps:
            p.set(False)
        self._applied_pump_state = False

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "temp": None if self.temp is None else round(self.temp, 2),
            "target": self.target,
            "target_tolerance_c": self.target_tolerance_c,
            "mode": self.mode,
            "manual_power": self.manual_power,
            "output": round(self.output, 1),
            "watts": round(self.total_watts * self.output / 100.0),
            "total_watts": self.total_watts,
            "boil_detect_c": self.boil_detect_c,
            "max_temp_c": self.max_temp_c,
            "pumps_wanted": self.pumps_wanted,
            "pump_rest": self._pump_rest,
            "pump_max_c": self.pump_max_c,
            "pumps_hot": self.pumps_hot,
            "locked": self.locked,
            "heaters": [{"id": h.id, "name": h.name, "power": round(h.power, 1), "watts": h.watts}
                        for h in self.heaters],
            "pumps": [{"id": p.id, "name": p.name, "on": p.is_on} for p in self.pumps],
            "pid": {"kp": self.pid.kp, "ki": self.pid.ki, "kd": self.pid.kd},
            "autotune": self.autotune.snapshot() if self.autotune else None,
        }
