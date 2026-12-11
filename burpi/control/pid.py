"""PID controller tuned for brewing kettles.

Two practical additions over a textbook PID:

* **Ramp band** - while the kettle is more than ``ramp_band`` degrees below
  target it simply runs at full power and keeps the integral empty. This is
  what every commercial all-in-one does, and it removes integral wind-up
  during long heat-ups.
* **Derivative on measurement** with light filtering, so target changes
  don't kick the output and sensor noise doesn't make the SSR chatter.
"""

from __future__ import annotations


class PID:
    def __init__(self, kp: float, ki: float, kd: float = 0.0,
                 out_min: float = 0.0, out_max: float = 100.0,
                 ramp_band: float | None = 3.0, d_filter: float = 0.2):
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.out_min = out_min
        self.out_max = out_max
        self.ramp_band = ramp_band
        self.d_filter = d_filter
        self.reset()

    def reset(self) -> None:
        self._integral = 0.0
        self._last_pv: float | None = None
        self._d = 0.0

    def set_gains(self, kp: float, ki: float, kd: float) -> None:
        self.kp, self.ki, self.kd = kp, ki, kd

    def update(self, setpoint: float, pv: float, dt: float) -> float:
        if dt <= 0:
            dt = 1e-3
        error = setpoint - pv

        if self.ramp_band is not None and error > self.ramp_band:
            self._integral = 0.0
            self._last_pv = pv
            self._d = 0.0
            return self.out_max

        if self._last_pv is not None and self.kd:
            raw_d = -(pv - self._last_pv) / dt
            self._d += (raw_d - self._d) * self.d_filter
        self._last_pv = pv

        p = self.kp * error
        d = self.kd * self._d
        candidate = self._integral + self.ki * error * dt
        unclamped = p + candidate + d
        # Conditional integration: only integrate if it doesn't push further into saturation.
        if (self.out_min < unclamped < self.out_max
                or (unclamped >= self.out_max and error < 0)
                or (unclamped <= self.out_min and error > 0)):
            self._integral = max(self.out_min, min(self.out_max, candidate))

        out = p + self._integral + d
        return max(self.out_min, min(self.out_max, out))
