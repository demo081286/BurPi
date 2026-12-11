"""Recipes: a list of steps BurPi can run on any single-kettle brewery.

Step types
----------
heat    Heat to ``target`` and continue automatically.
rest    Heat to ``target``, then hold it for ``minutes`` (the timer starts when the target is reached).
action  Ask the brewer to do something (``message``), optionally holding ``target``. Waits for "Done".
boil    Bring to a boil, then boil for ``minutes`` at ``power`` %, with ``hops`` alerts.
        Each hop has ``minutes`` = minutes before the end of the boil.
cool    Heaters off; continues when the temperature is at or below ``target``.

Every step may set ``pumps`` (true/false).

Imported recipes may also carry ``source`` (where the recipe came from, e.g. a Brewfather
recipe or batch id) and ``info`` (ingredients, targets and the fermentation plan, for display).
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

STEP_TYPES = ("heat", "rest", "action", "boil", "cool")


_SPECIAL = str.maketrans({"æ": "ae", "Æ": "Ae", "ø": "o", "Ø": "O", "ß": "ss", "đ": "d", "ł": "l"})


def slugify(text: str) -> str:
    text = text.translate(_SPECIAL)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "recipe"


def _num(value, field: str, lo: float, hi: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{field}' must be a number") from None
    if not lo <= v <= hi:
        raise ValueError(f"'{field}' must be between {lo:g} and {hi:g}")
    return v


def validate_recipe(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Recipe must be an object")
    name = str(data.get("name", "")).strip()
    if not name:
        raise ValueError("Recipe needs a name")
    steps_in = data.get("steps")
    if not isinstance(steps_in, list) or not steps_in:
        raise ValueError("Recipe needs at least one step")

    steps = []
    for i, s in enumerate(steps_in, 1):
        if not isinstance(s, dict):
            raise ValueError(f"Step {i} is not an object")
        t = s.get("type")
        if t not in STEP_TYPES:
            raise ValueError(f"Step {i}: unknown type '{t}'")
        out = {"type": t, "name": str(s.get("name") or t.capitalize()).strip(),
               "pumps": bool(s.get("pumps", False))}
        if t in ("heat", "rest", "cool"):
            out["target"] = _num(s.get("target"), f"step {i} target", 0, 100)
        if t == "action":
            out["message"] = str(s.get("message", "")).strip()
            if s.get("target") not in (None, ""):
                out["target"] = _num(s.get("target"), f"step {i} target", 0, 100)
        if t in ("rest", "boil"):
            out["minutes"] = _num(s.get("minutes"), f"step {i} minutes", 0, 600)
        if t == "boil":
            out["power"] = _num(s.get("power", 85), f"step {i} power", 10, 100)
            hops = []
            for j, h in enumerate(s.get("hops") or [], 1):
                hops.append({
                    "name": str(h.get("name", "")).strip() or f"Hop {j}",
                    "amount": str(h.get("amount", "")).strip(),
                    "minutes": _num(h.get("minutes"), f"step {i} hop {j} minutes", 0, 600),
                })
            hops.sort(key=lambda h: -h["minutes"])
            out["hops"] = hops
        steps.append(out)

    out = {
        "id": slugify(str(data.get("id") or name)),
        "name": name,
        "style": str(data.get("style", "")).strip(),
        "batch_l": data.get("batch_l"),
        "notes": str(data.get("notes", "")).strip(),
        "steps": steps,
    }
    for key in ("source", "info"):
        extra = _extra(data.get(key), key)
        if extra:
            out[key] = extra
    return out


MAX_EXTRA = 64 * 1024


def _extra(value, field: str) -> dict | None:
    """Optional metadata: any small JSON object."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise ValueError(f"'{field}' must be an object")
    if len(json.dumps(value, ensure_ascii=False)) > MAX_EXTRA:
        raise ValueError(f"'{field}' is too large")
    return value


def estimate_minutes(recipe: dict) -> float:
    """Timed minutes only (rests + boil); heating time depends on the machine."""
    return sum(s.get("minutes", 0) for s in recipe["steps"])


class RecipeStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, rid: str) -> Path:
        return self.folder / f"{slugify(rid)}.json"

    def list(self) -> list[dict]:
        out = []
        for p in sorted(self.folder.glob("*.json")):
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
                out.append({"id": r["id"], "name": r["name"], "style": r.get("style", ""),
                            "steps": len(r["steps"]), "minutes": estimate_minutes(r),
                            "batch_l": r.get("batch_l"), "source": r.get("source")})
            except Exception:
                continue
        return sorted(out, key=lambda r: r["name"].lower())

    def get(self, rid: str) -> dict | None:
        p = self._path(rid)
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, data: dict, overwrite: bool = True) -> dict:
        recipe = validate_recipe(data)
        if not overwrite:
            base, n = recipe["id"], 2
            while self._path(recipe["id"]).exists():
                recipe["id"] = f"{base}-{n}"
                n += 1
        tmp = self._path(recipe["id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(recipe, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._path(recipe["id"]))
        return recipe

    def delete(self, rid: str) -> bool:
        p = self._path(rid)
        if p.exists():
            p.unlink()
            return True
        return False
