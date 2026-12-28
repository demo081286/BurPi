"""Builds sensors and actors from the machine profile.

To support new hardware, add a driver class and one line in ``SENSOR_DRIVERS``
or ``ACTOR_DRIVERS``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .base import Heater, Sensor, Switch
from .simulator import SimHeater, SimSensor, SimSwitch, SimWorld


def _ds18b20(cfg):
    from .sensors import DS18B20
    return DS18B20(cfg["id"], cfg.get("name", cfg["id"]), address=cfg.get("address", ""),
                   offset_c=cfg.get("offset_c", 0.0))


def _max31865(cfg):
    from .sensors import MAX31865
    return MAX31865(cfg["id"], cfg.get("name", cfg["id"]),
                    spi_bus=cfg.get("spi_bus", 0), spi_device=cfg.get("spi_device", 0),
                    rtd_nominal=cfg.get("rtd_nominal", 1000.0),
                    ref_resistor=cfg.get("ref_resistor", 4300.0),
                    wires=cfg.get("wires", 2), mains_hz=cfg.get("mains_hz", 50),
                    offset_c=cfg.get("offset_c", 0.0))


def _ntc(cfg):
    from .sensors import ADS1115NTC
    return ADS1115NTC(cfg["id"], cfg.get("name", cfg["id"]),
                      i2c_bus=cfg.get("i2c_bus", 1), i2c_address=cfg.get("i2c_address", 0x48),
                      channel=cfg.get("channel", 0), r25=cfg.get("r25", 10000.0),
                      beta=cfg.get("beta", 3950.0), series_resistor=cfg.get("series_resistor", 10000.0),
                      supply_v=cfg.get("supply_v", 3.3), steinhart=cfg.get("steinhart"),
                      offset_c=cfg.get("offset_c", 0.0))


def _gpio_actor(cfg):
    from .gpio import GPIOHeater, GPIOSwitch
    if cfg.get("kind") == "heater":
        return GPIOHeater(cfg["id"], cfg.get("name", cfg["id"]), cfg.get("watts", 0.0),
                          pin=cfg["pin"], active_high=cfg.get("active_high", True),
                          window_s=cfg.get("window_s", 2.0))
    return GPIOSwitch(cfg["id"], cfg.get("name", cfg["id"]), cfg.get("kind", "switch"),
                      pin=cfg["pin"], active_high=cfg.get("active_high", True))


SENSOR_DRIVERS = {"ds18b20": _ds18b20, "max31865": _max31865, "ntc": _ntc}
ACTOR_DRIVERS = {"gpio": _gpio_actor}


@dataclass
class Hardware:
    sensors: dict[str, Sensor] = field(default_factory=dict)
    heaters: dict[str, Heater] = field(default_factory=dict)
    switches: dict[str, Switch] = field(default_factory=dict)
    contactor: Switch | None = None  # the main contactor; kept out of ``switches`` so nobody toggles it by hand
    world: SimWorld | None = None

    def close(self) -> None:
        # Heaters first: if anything below fails, the elements are already off.
        for h in self.heaters.values():
            h.close()
        if self.contactor:
            self.contactor.close()
        for s in self.switches.values():
            s.close()
        for s in self.sensors.values():
            s.close()


def build_hardware(config: dict, simulate: bool) -> Hardware:
    hw = Hardware()
    if simulate:
        sim_cfg = config.get("simulator", {})
        hw.world = SimWorld(ambient_c=sim_cfg.get("ambient_c", 18.0))
        sensor_to_kettle = {}
        actor_to_kettle = {}
        for k in config.get("kettles", []):
            sk = hw.world.add_kettle(
                k["id"],
                volume_l=k.get("volume_l", 50.0),
                start_c=sim_cfg.get("start_c"),
                loss_w_per_k=sim_cfg.get("loss_w_per_k", 12.0),
                boil_c=sim_cfg.get("boil_c", 100.0),
            )
            sensor_to_kettle[k["sensor"]] = sk
            for a in k.get("heaters", []) + k.get("pumps", []):
                actor_to_kettle[a] = sk
        for s in config.get("sensors", []):
            hw.sensors[s["id"]] = SimSensor(s["id"], s.get("name", s["id"]), sensor_to_kettle.get(s["id"]))
        for a in config.get("actors", []):
            name = a.get("name", a["id"])
            sk = actor_to_kettle.get(a["id"])
            if a.get("kind") == "heater":
                h = SimHeater(a["id"], name, a.get("watts", 0.0))
                hw.heaters[a["id"]] = h
                if sk:
                    sk.heaters.append(h)
            elif a.get("kind") == "contactor":
                hw.contactor = SimSwitch(a["id"], name, "contactor")
            else:
                sw = SimSwitch(a["id"], name, a.get("kind", "switch"))
                hw.switches[a["id"]] = sw
                if sk and a.get("kind") == "pump":
                    sk.pumps.append(sw)
        return hw

    try:
        for s in config.get("sensors", []):
            driver = SENSOR_DRIVERS.get(s.get("driver", ""))
            if driver is None:
                raise ValueError(f"Unknown sensor driver '{s.get('driver')}' for sensor '{s['id']}'")
            hw.sensors[s["id"]] = driver(s)
        for a in config.get("actors", []):
            driver = ACTOR_DRIVERS.get(a.get("driver", ""))
            if driver is None:
                raise ValueError(f"Unknown actor driver '{a.get('driver')}' for actor '{a['id']}'")
            dev = driver(a)
            if isinstance(dev, Heater):
                hw.heaters[a["id"]] = dev
            elif a.get("kind") == "contactor":
                hw.contactor = dev
            else:
                hw.switches[a["id"]] = dev
    except Exception:
        hw.close()
        raise
    return hw
