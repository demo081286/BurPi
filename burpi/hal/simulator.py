"""A physical simulation of a kettle, so BurPi can be developed and demoed without hardware.

The model is deliberately simple but honest: water + steel thermal mass,
heat loss to the room, a boiling ceiling, and a sensor that lags behind the
water (more when nothing circulates). It is good enough to tune PID values
and to rehearse a full brew day at 60x speed.
"""

from __future__ import annotations

import math
import random

from .base import Heater, Sensor, Switch

WATER_J_PER_KG_K = 4186.0


class SimKettle:
    def __init__(
        self,
        volume_l: float = 50.0,
        ambient_c: float = 18.0,
        start_c: float | None = None,
        loss_w_per_k: float = 12.0,
        steel_j_per_k: float = 7500.0,
        boil_c: float = 100.0,
        noise_c: float = 0.03,
    ):
        self.volume_l = volume_l
        self.ambient_c = ambient_c
        self.loss_w_per_k = loss_w_per_k
        self.steel_j_per_k = steel_j_per_k
        self.boil_c = boil_c
        self.noise_c = noise_c
        self.water_c = ambient_c if start_c is None else start_c
        self.sensor_c = self.water_c
        self.heaters: list[SimHeater] = []
        self.pumps: list[SimSwitch] = []
        # Fault injection for testing safety features.
        self.sensor_disconnected = False
        self.dry = False  # element runs but no water heats up (dry fire / broken element)

    def step(self, dt: float) -> None:
        power_w = sum(h.watts * h.power / 100.0 for h in self.heaters)
        if self.dry:
            power_w = 0.0
        loss_w = self.loss_w_per_k * (self.water_c - self.ambient_c)
        heat_capacity = self.volume_l * WATER_J_PER_KG_K + self.steel_j_per_k
        self.water_c += (power_w - loss_w) * dt / heat_capacity
        self.water_c = min(self.water_c, self.boil_c)

        circulating = any(p.is_on for p in self.pumps)
        tau = 6.0 if circulating else 25.0
        self.sensor_c += (self.water_c - self.sensor_c) * (1.0 - math.exp(-dt / tau))

    def read_sensor(self) -> float | None:
        if self.sensor_disconnected:
            return None
        return self.sensor_c + random.gauss(0.0, self.noise_c)


class SimWorld:
    def __init__(self, ambient_c: float = 18.0):
        self.ambient_c = ambient_c
        self.kettles: dict[str, SimKettle] = {}

    def add_kettle(self, kettle_id: str, **kwargs) -> SimKettle:
        k = SimKettle(ambient_c=self.ambient_c, **kwargs)
        self.kettles[kettle_id] = k
        return k

    def step(self, dt: float) -> None:
        for k in self.kettles.values():
            k.step(dt)


class SimSensor(Sensor):
    def __init__(self, id: str, name: str, kettle: SimKettle | None):
        super().__init__(id, name)
        self.kettle = kettle

    def read(self) -> float | None:
        if self.kettle is None:
            return None
        return self.kettle.read_sensor()


class SimHeater(Heater):
    pass


class SimSwitch(Switch):
    pass
