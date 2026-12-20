"""The brew log: a full record of every brew, kept on the Pi for the last brews.

Each brew gets its own folder under ``<data>/brews/<id>/``:

``brew.json``
    What was brewed and how it went: the recipe, brewer and kettle, start and end time, the
    result (done, stopped, interrupted), every step with its start and end, every event
    (targets reached, hop additions, alerts, pauses, safety faults), the measurements the
    brewer entered at the end, and whether the log was sent to Brewfather.
``samples.csv``
    One row every few seconds: time, minutes into the brew, temperature, target, heater power,
    pumps, step and phase. Opens in Excel, LibreOffice or Google Sheets.

The newest brews are kept (``KEEP_DEFAULT``, at least ``KEEP_MIN``); older ones are deleted when a
new brew starts. A brew that is running is never deleted.

Logging must never stop the brewery: the control loop treats an exception as a controller fault
and switches the heaters off. Every write here therefore catches its own errors (a full SD card, a
read-only file system) and only logs a warning.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

from .recipe import slugify

log = logging.getLogger(__name__)

KEEP_MIN = 30
KEEP_DEFAULT = 30
KEEP_MAX = 500
SAMPLE_COLUMNS = ["time", "minutes", "temp_c", "target_c", "power_pct", "pumps", "step", "phase"]
# Events that are part of a brew's story. Others (update requests, autotune …) are left out.
BREW_EVENTS = {
    "session_started", "session_recovered", "step_started", "target_reached", "action_required",
    "boil_started", "hop_addition", "cooled", "session_done", "session_stopped", "manual_override",
    "pumps_hot", "fault", "emergency_stop", "brew_paused", "brew_resumed", "step_skipped",
    "step_confirmed",
}
_ID = re.compile(r"^[0-9]{8}-[0-9]{6}(-[a-z0-9-]{1,48})?$")
MEASUREMENT_FIELDS = {
    # name: (low, high). Gravities are SG, volumes litres. Same names as Brewfather's batch fields.
    "measuredMashPh": (0, 14),
    "measuredPreBoilGravity": (0.1, 1.9),
    "measuredBoilSize": (0, 10000),
    "measuredOg": (0.1, 1.9),
    "measuredKettleSize": (0, 10000),
    "measuredBatchSize": (0, 10000),
}


def valid_id(brew_id: str) -> bool:
    return bool(_ID.match(str(brew_id or "")))


def _iso(ts: float | None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts)) if ts else ""


class BrewLogError(ValueError):
    """A request about the brew log that can't be done (unknown brew, bad value …)."""


class BrewLog:
    def __init__(self, folder: str | Path, keep: int = KEEP_DEFAULT):
        self.folder = Path(folder)
        self.keep = max(KEEP_MIN, min(KEEP_MAX, int(keep or KEEP_DEFAULT)))
        self.lock = threading.RLock()
        self.current: dict | None = None  # meta of the brew being logged
        self._start_process_s = 0.0
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.exception("Could not create the brew log folder %s", self.folder)

    # --- paths ----------------------------------------------------------------
    def _dir(self, brew_id: str) -> Path:
        if not valid_id(brew_id):
            raise BrewLogError("Unknown brew")
        return self.folder / brew_id

    def _meta_path(self, brew_id: str) -> Path:
        return self._dir(brew_id) / "brew.json"

    def _samples_path(self, brew_id: str) -> Path:
        return self._dir(brew_id) / "samples.csv"

    def _write_meta(self, meta: dict) -> None:
        path = self._meta_path(meta["id"])
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    def _save(self) -> None:
        if self.current is None:
            return
        try:
            self._write_meta(self.current)
        except OSError as exc:
            log.warning("Brew log: could not save %s: %s", self.current.get("id"), exc)

    # --- recording (called by the brewery under its lock) ---------------------
    def start(self, session, brewer: dict, process_s: float) -> str | None:
        """Begin the log of a new brew. Returns its id (None if it could not be created)."""
        recipe = session.recipe
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(session.started_at))
        base = f"{stamp}-{slugify(recipe.get('name', ''))[:40].strip('-') or 'brew'}"
        brew_id, n = base, 2
        while (self.folder / brew_id).exists():
            brew_id = f"{base[:46]}-{n}"
            n += 1
        meta = {
            "format": 1,
            "id": brew_id,
            "recipe": {"id": recipe.get("id"), "name": recipe.get("name", ""),
                       "style": recipe.get("style", ""), "source": recipe.get("source"),
                       "steps": recipe.get("steps", []), "info": recipe.get("info")},
            "brewer": brewer,
            "kettle": session.kettle_id,
            "started_at": session.started_at,
            "ended_at": None,
            "result": "running",
            "steps": [],
            "events": [],
            "faults": 0,
            "stats": {"max_temp_c": None, "samples": 0},
            "measurements": {},
            "notes": "",
            "brewfather": None,
        }
        with self.lock:
            try:
                self._dir(brew_id).mkdir(parents=True)
                self.current = meta
                self._start_process_s = process_s
                self._write_meta(meta)
            except OSError as exc:
                log.warning("Brew log: could not start a log for %s: %s", recipe.get("name"), exc)
                self.current = None
                return None
        self.prune()
        return brew_id

    def resume(self, brew_id: str | None, process_s: float) -> bool:
        """Continue logging a brew after BurPi restarted with the brew still open."""
        with self.lock:
            meta = self.get(brew_id) if brew_id and valid_id(brew_id) else None
            if meta is None:
                return False
            meta["result"] = "running"
            meta["ended_at"] = None
            self.current = meta
            # Minutes keep counting from the brew's real start.
            self._start_process_s = process_s - max(0.0, time.time() - meta["started_at"])
            self._save()
            return True

    def clock(self, process_s: float) -> float:
        """The time of day for the current brew, counted on the brewery's own (process) clock.

        On real hardware this is the wall clock. In the simulator, where time can run 30 times
        faster, it keeps the log's times, durations and samples consistent with each other.
        """
        if self.current is None:
            return time.time()
        return self.current["started_at"] + (process_s - self._start_process_s)

    @property
    def current_id(self) -> str | None:
        return self.current["id"] if self.current else None

    def sample(self, process_s: float, temp: float | None, target: float | None, power: float,
               pumps: bool, step: str, phase: str) -> None:
        cur = self.current
        if cur is None:
            return
        try:
            path = self._samples_path(cur["id"])
            new = not path.exists()
            with path.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(SAMPLE_COLUMNS)
                w.writerow([_iso(self.clock(process_s)), round((process_s - self._start_process_s) / 60, 2),
                            "" if temp is None else round(temp, 2), "" if target is None else target,
                            round(power, 1), int(bool(pumps)), step, phase])
            stats = cur["stats"]
            stats["samples"] += 1
            if temp is not None and (stats["max_temp_c"] is None or temp > stats["max_temp_c"]):
                stats["max_temp_c"] = round(temp, 2)
        except OSError as exc:
            log.warning("Brew log: could not write a sample: %s", exc)

    def event(self, type_: str, ts: float, data: dict) -> None:
        cur = self.current
        if cur is None or type_ not in BREW_EVENTS:
            return
        clean = {k: v for k, v in data.items() if isinstance(v, (str, int, float, bool, type(None)))}
        cur["events"].append({"time": ts, "type": type_, **clean})
        if type_ == "step_started":
            if cur["steps"] and cur["steps"][-1]["ended_at"] is None:
                cur["steps"][-1]["ended_at"] = ts
            cur["steps"].append({"index": data.get("index"), "name": data.get("name", ""),
                                 "type": data.get("step_type", ""), "started_at": ts, "ended_at": None})
        elif type_ == "fault":
            cur["faults"] += 1
        self._save()

    def finish(self, result: str, ts: float | None = None) -> str | None:
        """Close the log of the current brew: result is done, stopped or interrupted."""
        with self.lock:
            cur = self.current
            if cur is None:
                return None
            ts = ts or time.time()
            cur["result"] = result
            cur["ended_at"] = ts
            if cur["steps"] and cur["steps"][-1]["ended_at"] is None:
                cur["steps"][-1]["ended_at"] = ts
            self._save()
            self.current = None
            return cur["id"]

    def close_stale(self, keep_open: str | None = None) -> None:
        """Brews still marked running after a restart (power cut, crash) become interrupted."""
        for meta in self._all_meta():
            if meta.get("result") == "running" and meta["id"] != keep_open:
                last = max([meta["started_at"]] + [e["time"] for e in meta.get("events", [])])
                try:
                    samples = self._samples_path(meta["id"])
                    if samples.exists():
                        last = max(last, samples.stat().st_mtime)
                except OSError:
                    pass
                meta["result"] = "interrupted"
                meta["ended_at"] = last
                try:
                    self._write_meta(meta)
                except OSError as exc:
                    log.warning("Brew log: could not close %s: %s", meta["id"], exc)

    # --- reading ----------------------------------------------------------------
    def _all_meta(self) -> list[dict]:
        out = []
        try:
            folders = [p for p in self.folder.iterdir() if p.is_dir() and valid_id(p.name)]
        except OSError:
            return out
        for p in folders:
            try:
                meta = json.loads((p / "brew.json").read_text(encoding="utf-8"))
                if isinstance(meta, dict) and meta.get("id") == p.name:
                    out.append(meta)
            except (OSError, ValueError):
                log.warning("Brew log: skipping unreadable %s", p.name)
        out.sort(key=lambda m: m.get("started_at") or 0, reverse=True)
        return out

    @staticmethod
    def summary(meta: dict) -> dict:
        start, end = meta.get("started_at"), meta.get("ended_at")
        src = (meta.get("recipe") or {}).get("source") or {}
        return {
            "id": meta["id"],
            "name": (meta.get("recipe") or {}).get("name", ""),
            "style": (meta.get("recipe") or {}).get("style", ""),
            "brewer": (meta.get("brewer") or {}).get("name", ""),
            "started_at": start,
            "ended_at": end,
            "duration_s": round(end - start) if start and end else None,
            "result": meta.get("result"),
            "steps": len(meta.get("steps") or []),
            "faults": meta.get("faults", 0),
            "max_temp_c": (meta.get("stats") or {}).get("max_temp_c"),
            "has_measurements": bool(meta.get("measurements")),
            "batch_id": src.get("batch_id") if src.get("type") == "brewfather" else None,
            "brewfather": meta.get("brewfather"),
        }

    def list(self) -> list[dict]:
        with self.lock:
            return [self.summary(m) for m in self._all_meta()]

    def get(self, brew_id: str) -> dict | None:
        with self.lock:
            if self.current and self.current["id"] == brew_id:
                return json.loads(json.dumps(self.current))
            try:
                return json.loads(self._meta_path(brew_id).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None

    def require(self, brew_id: str) -> dict:
        meta = self.get(brew_id)
        if meta is None:
            raise BrewLogError("Unknown brew")
        return meta

    def samples_csv(self, brew_id: str) -> bytes:
        self.require(brew_id)
        try:
            return self._samples_path(brew_id).read_bytes()
        except FileNotFoundError:
            return (",".join(SAMPLE_COLUMNS) + "\r\n").encode()

    def samples(self, brew_id: str, max_points: int = 1500) -> list[list]:
        """The samples as [minutes, temp, target, power] rows, thinned to at most ``max_points``."""
        rows = list(csv.DictReader(io.StringIO(self.samples_csv(brew_id).decode("utf-8", "replace"))))
        step = max(1, -(-len(rows) // max_points))
        out = []
        f = lambda v: float(v) if v not in (None, "") else None  # noqa: E731
        for r in rows[::step]:
            try:
                out.append([f(r.get("minutes")), f(r.get("temp_c")), f(r.get("target_c")), f(r.get("power_pct"))])
            except ValueError:
                continue
        return out

    def detail(self, brew_id: str) -> dict:
        meta = self.require(brew_id)
        return {**meta, "summary": self.summary(meta), "points": self.samples(brew_id)}

    # --- changes ------------------------------------------------------------------
    def update(self, brew_id: str, data: dict) -> dict:
        """Save the measurements and notes the brewer typed in for a brew."""
        with self.lock:
            meta = self.require(brew_id)
            if "measurements" in data:
                m = {}
                for key, value in (data.get("measurements") or {}).items():
                    if key not in MEASUREMENT_FIELDS or value in (None, ""):
                        continue
                    try:
                        v = float(str(value).replace(",", "."))
                    except ValueError:
                        raise BrewLogError(f"'{key}' must be a number") from None
                    lo, hi = MEASUREMENT_FIELDS[key]
                    if not lo <= v <= hi:
                        raise BrewLogError(f"'{key}' must be between {lo:g} and {hi:g}")
                    m[key] = v
                meta["measurements"] = m
            if "notes" in data:
                meta["notes"] = str(data.get("notes") or "")[:4000]
            self._store(meta)
            return meta

    def set_brewfather(self, brew_id: str, info: dict) -> None:
        with self.lock:
            meta = self.get(brew_id)
            if meta is None:
                return
            meta["brewfather"] = info
            try:
                self._store(meta)
            except OSError as exc:
                log.warning("Brew log: could not save the Brewfather status: %s", exc)

    def _store(self, meta: dict) -> None:
        if self.current and self.current["id"] == meta["id"]:
            self.current.update({k: meta[k] for k in ("measurements", "notes", "brewfather")})
            meta = self.current
        self._write_meta(meta)

    def delete(self, brew_id: str) -> bool:
        with self.lock:
            if self.current_id == brew_id:
                raise BrewLogError("This brew is running right now")
            d = self._dir(brew_id)
            if not d.is_dir():
                return False
            shutil.rmtree(d, ignore_errors=True)
            return True

    def prune(self) -> list[str]:
        """Delete the oldest brews beyond ``keep``. The running brew always stays."""
        with self.lock:
            metas = self._all_meta()
            removed = []
            for meta in metas[self.keep:]:
                if meta["id"] == self.current_id:
                    continue
                shutil.rmtree(self.folder / meta["id"], ignore_errors=True)
                removed.append(meta["id"])
            if removed:
                log.info("Brew log: deleted %d old brew(s): %s", len(removed), ", ".join(removed))
            return removed

    # --- export -------------------------------------------------------------------
    def export_json(self, brew_id: str) -> bytes:
        meta = self.require(brew_id)
        rows = list(csv.reader(io.StringIO(self.samples_csv(brew_id).decode("utf-8", "replace"))))
        doc = {**meta, "sample_columns": rows[0] if rows else SAMPLE_COLUMNS, "samples": rows[1:]}
        return json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")

    def summary_text(self, brew_id: str) -> str:
        """A short, human-readable report that goes into every export."""
        m = self.require(brew_id)
        s = self.summary(m)
        lines = [f"BurPi brew log: {s['name']}", "=" * 40,
                 f"Started:  {_iso(m.get('started_at'))}", f"Ended:    {_iso(m.get('ended_at'))}",
                 f"Result:   {s['result']}", f"Brewer:   {s['brewer']}"]
        if s["duration_s"]:
            lines.append(f"Duration: {s['duration_s'] // 3600} h {s['duration_s'] % 3600 // 60} min")
        if s["max_temp_c"] is not None:
            lines.append(f"Max temp: {s['max_temp_c']} °C")
        lines.append(f"Faults:   {s['faults']}")
        if m.get("steps"):
            lines += ["", "Steps", "-----"]
            for st in m["steps"]:
                dur = (st["ended_at"] - st["started_at"]) / 60 if st.get("ended_at") else None
                lines.append(f"{_iso(st['started_at'])[11:16]}  {st['name']}"
                             + (f"  ({dur:.0f} min)" if dur is not None else ""))
        if m.get("measurements"):
            lines += ["", "Measurements", "------------"]
            lines += [f"{k}: {v}" for k, v in m["measurements"].items()]
        if m.get("notes"):
            lines += ["", "Notes", "-----", m["notes"]]
        events = [e for e in m.get("events", []) if e["type"] not in ("step_started",)]
        if events:
            lines += ["", "Events", "------"]
            for e in events:
                extra = ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("time", "type", "id"))
                lines.append(f"{_iso(e['time'])[11:19]}  {e['type']}" + (f"  {extra}" if extra else ""))
        return "\n".join(lines) + "\n"

    def write_zip(self, ids: list[str], fileobj) -> int:
        """Write the given brews to ``fileobj`` as one zip, a folder per brew. Returns the count."""
        n = 0
        with zipfile.ZipFile(fileobj, "w", zipfile.ZIP_DEFLATED) as z:
            for brew_id in ids:
                meta = self.get(brew_id)
                if meta is None:
                    continue
                z.writestr(f"{brew_id}/brew.json", json.dumps(meta, ensure_ascii=False, indent=1))
                z.writestr(f"{brew_id}/samples.csv", self.samples_csv(brew_id))
                z.writestr(f"{brew_id}/summary.txt", self.summary_text(brew_id))
                n += 1
        return n

    def zip_bytes(self, ids: list[str]) -> bytes:
        buf = io.BytesIO()
        self.write_zip(ids, buf)
        return buf.getvalue()

    def all_ids(self) -> list[str]:
        return [m["id"] for m in self._all_meta()]
