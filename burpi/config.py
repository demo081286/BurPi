"""Machine profile (TOML) + user settings (JSON written by the UI)."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path


def load_config(path: str | Path) -> dict:
    path = Path(path)
    with path.open("rb") as f:
        cfg = tomllib.load(f)
    cfg.setdefault("burpi", {})
    cfg.setdefault("sensors", [])
    cfg.setdefault("actors", [])
    cfg.setdefault("kettles", [])
    _validate(cfg)
    cfg["_path"] = str(path.resolve())
    return cfg


def _validate(cfg: dict) -> None:
    sensor_ids = {s["id"] for s in cfg["sensors"]}
    actors = {a["id"]: a for a in cfg["actors"]}
    if len(sensor_ids) != len(cfg["sensors"]) or len(actors) != len(cfg["actors"]):
        raise ValueError("Sensor and actor ids must be unique")
    if sum(a.get("kind") == "contactor" for a in actors.values()) > 1:
        raise ValueError("The profile can have only one actor of kind 'contactor'")
    if not cfg["kettles"]:
        raise ValueError("The profile needs at least one [[kettles]] entry")
    for k in cfg["kettles"]:
        if k.get("sensor") not in sensor_ids:
            raise ValueError(f"Kettle '{k.get('id')}' refers to unknown sensor '{k.get('sensor')}'")
        for h in k.get("heaters", []):
            if actors.get(h, {}).get("kind") != "heater":
                raise ValueError(f"Kettle '{k['id']}': '{h}' is not an actor of kind 'heater'")
        for p in k.get("pumps", []):
            if p not in actors:
                raise ValueError(f"Kettle '{k['id']}': unknown pump '{p}'")
            if actors[p].get("kind") == "contactor":
                raise ValueError(f"Kettle '{k['id']}': the contactor '{p}' can't be a pump")


class Settings:
    """Small JSON file for things the brewer changes in the UI (language, PID gains, Brewfather)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value) -> None:
        self.data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)  # may hold API keys (Brewfather)
        except OSError:
            pass
        tmp.replace(self.path)
