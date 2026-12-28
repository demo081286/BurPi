"""Brewer (machine profile) selection and custom brewers made in the UI.

The profile given with ``--config`` (``/etc/burpi/config.toml`` on a Pi) is the *site* profile. It
always supplies the site settings (``[security]``, ``[update]``, host, port, data folder). The
brewer that runs can be:

- ``site``: the hardware in the site profile itself (the default, as before),
- a built-in profile from ``config/*.toml`` in the BurPi release,
- a custom brewer from ``<data_dir>/brewers/`` (made in the UI as ``.json``, or a ``.toml`` file
  copied there by hand).

The choice and the simulator switch are kept in ``<data_dir>/brewer.json`` so that the control
process and ``burpi.safeoff`` (which runs as root after BurPi stops) agree on which GPIO pins are
in use.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tomllib
from pathlib import Path

from .config import _validate, load_config

log = logging.getLogger(__name__)

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "config"
SELECTION_FILE = "brewer.json"
SITE = "site"

# BCM pins that can drive an SSR or relay. 2/3 are I2C (ADS1115 for NTC probes),
# 7-11 are SPI0 (MAX31865), 4 is 1-wire.
USABLE_PINS = range(2, 28)
SPI_PINS = {7, 8, 9, 10, 11}
I2C_PINS = {2, 3}
ONEWIRE_PIN = 4
MAX_HEATERS = 4
MAX_PUMPS = 4

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class BrewerError(ValueError):
    """A brewer that can't be chosen or saved; the message is shown in the UI."""


# --- selection ----------------------------------------------------------------
def read_selection(data_dir: str | Path) -> dict:
    path = Path(data_dir) / SELECTION_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def write_selection(data_dir: str | Path, brewer: str, simulate: bool) -> None:
    path = Path(data_dir) / SELECTION_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"brewer": brewer, "simulate": bool(simulate)}, indent=2), encoding="utf-8")
    tmp.replace(path)


# --- custom brewer spec <-> profile --------------------------------------------
def _num(spec: dict, key: str, default, lo: float, hi: float, label: str) -> float:
    value = spec.get(key, default)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise BrewerError(f"{label} must be a number") from None
    if not lo <= value <= hi:
        raise BrewerError(f"{label} must be between {lo:g} and {hi:g}")
    return value


def _pin(value, label: str) -> int:
    try:
        pin = int(value)
    except (TypeError, ValueError):
        raise BrewerError(f"{label}: GPIO pin must be a number") from None
    if pin not in USABLE_PINS:
        raise BrewerError(f"{label}: GPIO pin must be between 2 and 27 (BCM numbering)")
    return pin


def validate_spec(spec: dict) -> dict:
    """Check a custom brewer from the UI and return a clean copy."""
    if not isinstance(spec, dict):
        raise BrewerError("Brewer must be an object")
    name = str(spec.get("name") or "").strip()[:60]
    if not name:
        raise BrewerError("Give the brewer a name")

    sensor = spec.get("sensor") or {}
    driver = sensor.get("driver", "ds18b20")
    if driver == "ds18b20":
        address = str(sensor.get("address") or "").strip()
        if address and not re.fullmatch(r"[0-9a-fA-F]{2}-[0-9a-fA-F]{12}", address):
            raise BrewerError("DS18B20 address looks like 28-0123456789ab (see /sys/bus/w1/devices)")
        clean_sensor = {"driver": "ds18b20", "address": address.lower()}
        reserved = {ONEWIRE_PIN: "1-wire (DS18B20)"}
    elif driver == "max31865":
        rtd = int(_num(sensor, "rtd_nominal", 1000, 100, 1000, "RTD type"))
        if rtd not in (100, 1000):
            raise BrewerError("RTD type must be PT100 or PT1000")
        wires = int(_num(sensor, "wires", 2, 2, 4, "Sensor wires"))
        clean_sensor = {"driver": "max31865", "rtd_nominal": rtd,
                        "ref_resistor": _num(sensor, "ref_resistor", 4300 if rtd == 1000 else 430, 100, 10000,
                                             "Reference resistor"),
                        "wires": wires, "spi_device": int(_num(sensor, "spi_device", 0, 0, 1, "SPI device"))}
        reserved = {p: "SPI (MAX31865)" for p in SPI_PINS}
    elif driver == "ntc":
        address = int(_num(sensor, "i2c_address", 0x48, 0x48, 0x4B, "ADS1115 address"))
        clean_sensor = {"driver": "ntc",
                        "r25": _num(sensor, "r25", 10000, 1000, 500000, "Thermistor resistance at 25 °C"),
                        "beta": _num(sensor, "beta", 3950, 2000, 6000, "Thermistor B value"),
                        "series_resistor": _num(sensor, "series_resistor", 10000, 1000, 500000, "Series resistor"),
                        "channel": int(_num(sensor, "channel", 0, 0, 3, "ADS1115 channel")),
                        "i2c_address": address}
        reserved = {p: "I2C (ADS1115)" for p in I2C_PINS}
    else:
        raise BrewerError("Sensor must be a DS18B20, a MAX31865 (PT100/PT1000) or an NTC thermistor (ADS1115)")
    clean_sensor["offset_c"] = _num(sensor, "offset_c", 0, -10, 10, "Sensor offset")

    used: dict[int, str] = {}

    def outputs(key: str, label: str, limit: int, heater: bool) -> list[dict]:
        items = [{"name": label, "pin": spec["contactor_pin"]}] if key == "contactor" else spec.get(key) or []
        if not isinstance(items, list) or len(items) > limit:
            raise BrewerError(f"At most {limit} {key}")
        clean = []
        for i, item in enumerate(items, 1):
            item_name = str(item.get("name") or f"{label} {i}").strip()[:40]
            pin = _pin(item.get("pin"), item_name)
            if pin in reserved:
                raise BrewerError(f"{item_name}: GPIO{pin} is used by {reserved[pin]}")
            if pin in used:
                raise BrewerError(f"{item_name}: GPIO{pin} is already used by {used[pin]}")
            used[pin] = item_name
            out = {"name": item_name, "pin": pin}
            if heater:
                out["watts"] = _num(item, "watts", 0, 100, 10000, f"{item_name} watts")
            clean.append(out)
        return clean

    heaters = outputs("heaters", "Element", MAX_HEATERS, True)
    if not heaters:
        raise BrewerError("A brewer needs at least one heating element")
    pumps = outputs("pumps", "Pump", MAX_PUMPS, False)

    contactor_pin = spec.get("contactor_pin")
    if contactor_pin in (None, "", 0):
        contactor_pin = None
    else:
        contactor_pin = outputs("contactor", "Main contactor", 1, False)[0]["pin"]

    max_temp = _num(spec, "max_temp_c", 105, 50, 110, "Max temperature")
    boil = _num(spec, "boil_detect_c", 98.5, 85, 100, "Boil detection")
    if boil >= max_temp:
        raise BrewerError("Boil detection must be below the max temperature")
    pump_max = spec.get("pump_max_c")
    pump_max = None if pump_max in (None, "", 0) else _num(spec, "pump_max_c", 0, 40, 100, "Pump stop temperature")
    if pump_max is not None and not pumps:
        pump_max = None
    pid = spec.get("pid") or {}
    cycle = spec.get("pump_cycle") or {}
    return {
        "name": name,
        "volume_l": _num(spec, "volume_l", 30, 1, 500, "Volume"),
        "sensor": clean_sensor,
        "heaters": heaters,
        "pumps": pumps,
        "contactor_pin": contactor_pin,
        "active_high": bool(spec.get("active_high", True)),
        "max_temp_c": max_temp,
        "boil_detect_c": boil,
        "pump_max_c": pump_max,
        "pid": {"kp": _num(pid, "kp", 25, 0, 1000, "Kp"), "ki": _num(pid, "ki", 0.04, 0, 100, "Ki"),
                "kd": _num(pid, "kd", 0, 0, 1000, "Kd"), "ramp_band": _num(pid, "ramp_band", 3, 0, 20, "Ramp band")},
        "pump_cycle": {"on_s": int(_num(cycle, "on_s", 0, 0, 7200, "Pump on time")),
                       "off_s": int(_num(cycle, "off_s", 0, 0, 3600, "Pump pause"))},
    }


def spec_to_profile(spec: dict) -> dict:
    """Turn a (validated) custom brewer into a machine profile like the TOML files."""
    sensor = {"id": "kettle_temp", "name": "Kettle", **spec["sensor"]}
    if sensor["driver"] == "max31865":
        sensor.setdefault("spi_bus", 0)
    if sensor["driver"] == "ntc":
        sensor.setdefault("i2c_bus", 1)
    actors = []
    for i, h in enumerate(spec["heaters"], 1):
        actors.append({"id": f"heater_{i}", "name": h["name"], "kind": "heater", "driver": "gpio",
                       "pin": h["pin"], "watts": h["watts"], "active_high": spec["active_high"], "window_s": 2.0})
    for i, p in enumerate(spec["pumps"], 1):
        actors.append({"id": f"pump_{i}", "name": p["name"], "kind": "pump", "driver": "gpio",
                       "pin": p["pin"], "active_high": spec["active_high"]})
    if spec.get("contactor_pin"):
        actors.append({"id": "contactor", "name": "Main contactor", "kind": "contactor", "driver": "gpio",
                       "pin": spec["contactor_pin"], "active_high": spec["active_high"]})
    kettle = {"id": "main", "name": spec["name"], "sensor": "kettle_temp",
              "heaters": [a["id"] for a in actors if a["kind"] == "heater"],
              "pumps": [a["id"] for a in actors if a["kind"] == "pump"],
              "volume_l": spec["volume_l"], "boil_detect_c": spec["boil_detect_c"],
              "max_temp_c": spec["max_temp_c"], "target_tolerance_c": 0.3, "pid": dict(spec["pid"])}
    if spec.get("pump_max_c"):
        kettle["pump_max_c"] = spec["pump_max_c"]
    if spec["pump_cycle"]["on_s"] and spec["pump_cycle"]["off_s"]:
        kettle["pump_cycle"] = dict(spec["pump_cycle"])
    return {"burpi": {"name": spec["name"]}, "sensors": [sensor], "actors": actors, "kettles": [kettle]}


def profile_to_spec(cfg: dict) -> dict | None:
    """Best-effort reverse, to start a custom brewer from an existing one. None if it doesn't fit."""
    if len(cfg.get("kettles", [])) != 1 or len(cfg.get("sensors", [])) != 1:
        return None
    k = cfg["kettles"][0]
    actors = {a["id"]: a for a in cfg.get("actors", [])}
    if any(a.get("driver") != "gpio" for a in actors.values()):
        return None
    s = dict(cfg["sensors"][0])
    if s.get("steinhart") or s.get("supply_v", 3.3) != 3.3 or s.get("i2c_bus", 1) != 1:
        return None  # NTC settings the UI form doesn't have; copy the TOML file instead
    sensor = {key: s[key] for key in ("driver", "address", "rtd_nominal", "ref_resistor", "wires",
                                      "spi_device", "r25", "beta", "series_resistor", "channel",
                                      "i2c_address", "offset_c") if key in s}
    heaters = [actors[h] for h in k.get("heaters", [])]
    return {
        "name": cfg.get("burpi", {}).get("name", k.get("name", "")),
        "volume_l": k.get("volume_l", 30),
        "sensor": sensor,
        "heaters": [{"name": h.get("name", h["id"]), "pin": h["pin"], "watts": h.get("watts", 0)} for h in heaters],
        "pumps": [{"name": actors[p].get("name", p), "pin": actors[p]["pin"]} for p in k.get("pumps", [])],
        "contactor_pin": next((a["pin"] for a in actors.values() if a.get("kind") == "contactor"), None),
        "active_high": all(a.get("active_high", True) for a in actors.values()),
        "max_temp_c": k.get("max_temp_c", 105),
        "boil_detect_c": k.get("boil_detect_c", 98.5),
        "pump_max_c": k.get("pump_max_c"),
        "pid": {key: k.get("pid", {}).get(key, d) for key, d in (("kp", 25), ("ki", 0.04), ("kd", 0), ("ramp_band", 3))},
        "pump_cycle": {"on_s": k.get("pump_cycle", {}).get("on_s", 0), "off_s": k.get("pump_cycle", {}).get("off_s", 0)},
    }


# --- the store -------------------------------------------------------------------
class BrewerStore:
    def __init__(self, site_path: str | Path, data_dir: str | Path, builtin_dir: Path = BUILTIN_DIR):
        self.site_path = Path(site_path)
        self.data_dir = Path(data_dir)
        self.custom_dir = self.data_dir / "brewers"
        self.builtin_dir = Path(builtin_dir)

    # ids: "site", "builtin:<stem>", "custom:<stem>"
    def _builtin_path(self, stem: str) -> Path | None:
        p = self.builtin_dir / f"{stem}.toml"
        return p if _ID_RE.match(stem) and p.is_file() else None

    def _custom_paths(self, stem: str) -> list[Path]:
        if not _ID_RE.match(stem):
            return []
        return [p for p in (self.custom_dir / f"{stem}.json", self.custom_dir / f"{stem}.toml") if p.is_file()]

    def load_profile(self, brewer_id: str) -> dict:
        """The brewer's own profile (hardware part only matters to the caller)."""
        if brewer_id == SITE:
            return load_config(self.site_path)
        kind, _, stem = brewer_id.partition(":")
        if kind == "builtin" and (p := self._builtin_path(stem)):
            return load_config(p)
        if kind == "custom" and (paths := self._custom_paths(stem)):
            p = paths[0]
            if p.suffix == ".toml":
                return load_config(p)
            cfg = spec_to_profile(validate_spec(json.loads(p.read_text(encoding="utf-8"))))
            _validate(cfg)
            cfg["_path"] = str(p.resolve())
            return cfg
        raise BrewerError(f"Unknown brewer '{brewer_id}'")

    def list(self) -> list[dict]:
        out = []
        try:
            site = load_config(self.site_path)
            out.append(self._summary(SITE, site, "site"))
        except Exception as exc:  # noqa: BLE001 - show it, don't hide the others
            out.append({"id": SITE, "name": self.site_path.name, "kind": "site", "error": str(exc)})
        for kind, folder in (("builtin", self.builtin_dir), ("custom", self.custom_dir)):
            if not folder.is_dir():
                continue
            for p in sorted(folder.iterdir()):
                if p.suffix not in ((".toml",) if kind == "builtin" else (".toml", ".json")):
                    continue
                if kind == "builtin" and p.resolve() == self.site_path.resolve():
                    continue
                bid = f"{kind}:{p.stem}"
                try:
                    out.append(self._summary(bid, self.load_profile(bid), kind))
                except Exception as exc:  # noqa: BLE001
                    out.append({"id": bid, "name": p.stem, "kind": kind, "error": str(exc)})
        return out

    @staticmethod
    def _summary(bid: str, cfg: dict, kind: str) -> dict:
        actors = {a["id"]: a for a in cfg["actors"]}
        k = cfg["kettles"][0]
        return {
            "id": bid, "kind": kind, "name": cfg["burpi"].get("name", bid),
            "editable": kind == "custom" and cfg.get("_path", "").endswith(".json"),
            "volume_l": k.get("volume_l"),
            "watts": sum(actors[h].get("watts", 0) for kt in cfg["kettles"] for h in kt.get("heaters", [])),
            "heaters": sum(len(kt.get("heaters", [])) for kt in cfg["kettles"]),
            "pumps": sum(len(kt.get("pumps", [])) for kt in cfg["kettles"]),
            "sensors": [s.get("driver", "") for s in cfg["sensors"]],
        }

    def spec(self, brewer_id: str) -> dict:
        """A custom brewer as the UI form wants it (to edit it, or to start a new one from it)."""
        kind, _, stem = brewer_id.partition(":")
        if kind == "custom":
            paths = self._custom_paths(stem)
            if paths and paths[0].suffix == ".json":
                return validate_spec(json.loads(paths[0].read_text(encoding="utf-8")))
        spec = profile_to_spec(self.load_profile(brewer_id))
        if spec is None:
            raise BrewerError("This brewer can't be copied in the UI; copy its TOML file instead")
        return spec

    def save(self, spec: dict, brewer_id: str | None = None) -> str:
        clean = validate_spec(spec)
        if brewer_id:
            kind, _, stem = brewer_id.partition(":")
            paths = self._custom_paths(stem) if kind == "custom" else []
            if not paths or paths[0].suffix != ".json":
                raise BrewerError("Only custom brewers made here can be edited")
        else:
            from .brew.recipe import slugify  # noqa: PLC0415
            base = slugify(clean["name"])[:50] or "brewer"
            stem, n = base, 2
            while self._custom_paths(stem):
                stem, n = f"{base}-{n}", n + 1
        _validate(spec_to_profile(clean))
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        path = self.custom_dir / f"{stem}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return f"custom:{stem}"

    def delete(self, brewer_id: str) -> None:
        kind, _, stem = brewer_id.partition(":")
        paths = self._custom_paths(stem) if kind == "custom" else []
        if not paths:
            raise BrewerError("Only custom brewers can be deleted")
        for p in paths:
            os.remove(p)


def merge(site: dict, brewer: dict) -> dict:
    """Site settings from the site profile + hardware from the brewer profile."""
    cfg = {key: value for key, value in brewer.items() if key not in ("security", "update")}
    for key in ("security", "update"):
        if key in site:
            cfg[key] = site[key]
    cfg["burpi"] = {**site.get("burpi", {}), "name": brewer.get("burpi", {}).get("name", site["burpi"].get("name"))}
    if "safety" not in brewer and "safety" in site:
        cfg["safety"] = site["safety"]
    return cfg


def resolve(site_path: str | Path, data_dir: str | Path) -> tuple[str, dict, dict]:
    """The chosen brewer id, the merged profile to run, and the saved selection."""
    site = load_config(site_path)
    selection = read_selection(data_dir)
    bid = selection.get("brewer") or SITE
    if bid == SITE:
        return SITE, site, selection
    store = BrewerStore(site_path, data_dir)
    try:
        return bid, merge(site, store.load_profile(bid)), selection
    except Exception:  # noqa: BLE001 - a broken custom brewer must not stop BurPi from starting
        log.exception("Brewer '%s' could not be loaded; using the site profile", bid)
        return SITE, site, selection


def gpio_actors(cfg: dict) -> list[dict]:
    return [a for a in cfg.get("actors", []) if a.get("driver") == "gpio"]
