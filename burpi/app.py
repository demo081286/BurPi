"""The brewery: wires hardware, kettles, safety and the brew session together and runs the control loop."""

from __future__ import annotations

import json
import logging
import math
import os
import shutil
import socket
import threading
import time
from collections import deque
from pathlib import Path

from . import DONATE_URL, __version__
from .brew.beerxml import parse_beerxml
from .brew.brewlog import KEEP_DEFAULT, BrewLog, BrewLogError
from .brew.recipe import RecipeStore
from .brew.session import Session
from .brewfather.service import BrewfatherService
from .license import LicenseManager
from .config import Settings
from .control.autotune import AutotuneError
from .control.contactor import MainContactor
from .control.kettle import Kettle
from .hal import build_hardware
from .network import NetworkService
from .safety import Safety
from .usb import SimulatedUsb, UsbDrives, UsbError, free_bytes
from .updater import CHANNELS, Updater, parse_version

log = logging.getLogger(__name__)

REPO_RECIPES = Path(__file__).resolve().parent.parent / "recipes"

# UI languages. Keep in sync with LANGUAGES in web/i18n.js (tests check this).
LANGUAGES = ("cs", "da", "de", "en", "es", "fi", "fr", "is", "nb", "pl", "pt", "sk", "sv")

# deploy/install.sh leaves this file in the data folder so the welcome screen (language, then
# WiFi) shows again after a reinstall, even though settings.json is kept.
FIRST_RUN_MARKER = "first-run"


class CommandError(Exception):
    """A user command that can't be carried out; the message is shown in the UI."""


def _sd_notify(msg: str) -> None:
    """Tell systemd we're alive (WatchdogSec in the unit). No-op outside systemd."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(msg.encode())
    except OSError:
        pass


class Brewery:
    TICK_REAL_S = 0.5
    HISTORY_EVERY_S = 5.0
    LOG_EVERY_S = 5.0  # brew log sample interval

    def __init__(self, config: dict, simulate: bool = False, speed: float = 1.0,
                 data_dir: str | Path | None = None, brewer_id: str = "site"):
        self.config = config
        self.brewer_id = brewer_id
        # PID gains tuned in the UI belong to one brewer; "pid" is the site profile's (as before).
        self._pid_key = "pid" if brewer_id == "site" else f"pid@{brewer_id}"
        self.simulate = simulate
        self.speed = max(1.0, float(speed)) if simulate else 1.0
        bcfg = config.get("burpi", {})
        self.name = bcfg.get("name", "BurPi")
        self.data_dir = Path(data_dir or bcfg.get("data_dir", "data")).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        fresh = not (self.data_dir / "settings.json").exists()
        self.settings = Settings(self.data_dir / "settings.json")
        self._init_welcome(fresh)
        self.language = self.settings.get("language", bcfg.get("language", "en"))
        if self.language not in LANGUAGES:
            self.language = "en"
        self.temp_unit = self.settings.get("temp_unit", "C")  # display only; BurPi works in °C

        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.seq = 0

        self.hw = build_hardware(config, simulate)
        self.contactor = MainContactor(self.hw.contactor)
        self.kettles: dict[str, Kettle] = {}
        for kc in config["kettles"]:
            k = Kettle(kc, self.hw.sensors[kc["sensor"]],
                       [self.hw.heaters[h] for h in kc.get("heaters", [])],
                       [self.hw.switches[p] for p in kc.get("pumps", [])])
            gains = self.settings.get(self._pid_key, {}).get(k.id)
            if gains:
                k.pid.set_gains(gains["kp"], gains["ki"], gains["kd"])
            self.kettles[k.id] = k
        self.main_kettle = next(iter(self.kettles.values()))

        self.safety = Safety(config.get("safety"))
        self.safety.on_fault = lambda f: self._emit("fault", code=f.code, kettle=f.kettle, **f.params)

        self.events: deque = deque(maxlen=60)
        self._event_id = 0
        self.process_s = 0.0
        self.history: dict[str, deque] = {k: deque(maxlen=int(6 * 3600 / self.HISTORY_EVERY_S))
                                          for k in self.kettles}
        self._next_history = 0.0
        self._next_log = 0.0
        # Full log of every brew, the last 30 (or [logging] keep_brews) kept on the Pi.
        lcfg = config.get("logging", {})
        self.brew_log = BrewLog(self.data_dir / "brews", keep=lcfg.get("keep_brews", KEEP_DEFAULT))
        self.usb = SimulatedUsb(self.data_dir / "sim-usb") if simulate else UsbDrives()
        self._usb_busy = threading.Lock()
        self._last_brew_id: str | None = None

        self.recipes = RecipeStore(self.data_dir / "recipes")
        if not self.recipes.list() and REPO_RECIPES.is_dir():
            for p in REPO_RECIPES.glob("*.json"):
                shutil.copy(p, self.recipes.folder / p.name)

        self.updater = Updater(config.get("update"), self.data_dir)
        # BurPi Pro: one license per device (settings.json is shared by every brewer profile).
        self.license = LicenseManager(self.settings)
        self.brewfather = BrewfatherService(self.settings, self.recipes, lambda: self.language,
                                            sample=self.stream_sample, simulate=simulate,
                                            device_name=self.name,
                                            pro=lambda: self.license.has("brewfather"))
        self.brewfather.brew_log = self.brew_log
        # Network status for the top bar and WiFi setup. Never touched while holding self.lock:
        # joining a WiFi network can take half a minute.
        self.network = NetworkService(self.settings, simulate=simulate)

        self.session: Session | None = None
        self._session_path = self.data_dir / "session.json"
        self._restore_session()
        self.brew_log.close_stale(keep_open=self.brew_log.current_id)
        self._last_persist = 0.0

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- welcome screen and what's new -------------------------------------
    def _init_welcome(self, fresh: bool) -> None:
        marker = self.data_dir / FIRST_RUN_MARKER
        if marker.exists():
            self.settings.set("setup_done", False)
            try:
                marker.unlink()
            except OSError:
                log.warning("Could not remove %s", marker)
        elif "setup_done" not in self.settings.data:
            # Installs from before the welcome screen are set up already; they get "what's new".
            self.settings.set("setup_done", not fresh)

    @property
    def welcome(self) -> str | None:
        """Which full-screen welcome to show: "setup" (first run), "whats_new" (after an
        upgrade) or None."""
        if not self.settings.get("setup_done", False):
            return "setup"
        seen = self.settings.get("seen_version")
        if seen == __version__:
            return None
        cur, old = parse_version(__version__), parse_version(seen) if seen else None
        if cur is not None and (old is None or cur > old):
            return "whats_new"
        return None

    def finish_welcome(self) -> None:
        with self.lock:
            self.settings.set("setup_done", True)
            self.settings.set("seen_version", __version__)
            self.seq += 1
            self.changed.notify_all()

    def whats_new(self) -> dict:
        seen = self.settings.get("seen_version")
        return self.updater.notes_since(seen if seen != __version__ else None, __version__)

    # --- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="control-loop", daemon=True)
        self._thread.start()
        self.brewfather.start()
        self.network.start()
        _sd_notify("READY=1")

    def close(self) -> None:
        self._stop.set()
        self.brewfather.close()
        self.network.close()
        if self._thread:
            self._thread.join(timeout=3)
        with self.lock:
            for k in self.kettles.values():
                k.all_off()
            self._persist_session(force=True)
            self.hw.close()
            self.changed.notify_all()  # live streams notice and reconnect

    def _loop(self) -> None:
        next_t = time.monotonic()
        while not self._stop.is_set():
            dt_total = self.TICK_REAL_S * self.speed
            n = max(1, math.ceil(dt_total / 1.0))
            with self.lock:
                try:
                    for _ in range(n):
                        self.tick(dt_total / n)
                except Exception:
                    log.exception("Control loop error; heaters forced off")
                    for k in self.kettles.values():
                        for h in k.heaters:
                            h.set_power(0)
                    self.contactor.open()
                    self._emit("fault", code="controller_error", kettle="")
                self.seq += 1
                self.changed.notify_all()
                if time.monotonic() - self._last_persist > 5:
                    self._persist_session()
            _sd_notify("WATCHDOG=1")
            next_t += self.TICK_REAL_S
            delay = next_t - time.monotonic()
            if delay < -1:
                next_t = time.monotonic()
                delay = 0
            self._stop.wait(max(0.0, delay))

    def tick(self, dt: float) -> None:
        """One control step of ``dt`` process seconds. Public so tests can drive time."""
        if self.hw.world:
            self.hw.world.step(dt)
        for k in self.kettles.values():
            k.read()
            self.safety.check(k, dt)
        if self.session and self.session.state == "running":
            self.session.tick(dt, self.kettles[self.session.kettle_id])
        # A locked kettle opens the contactor for everything: the fault may be an SSR stuck on.
        self.contactor.update(any(k.needs_mains() for k in self.kettles.values())
                              and not any(k.locked for k in self.kettles.values()), dt)
        for k in self.kettles.values():
            k.power_ready = self.contactor.ready
            was_hot = k.pumps_hot
            k.control(dt)
            if k.pumps_hot and not was_hot and k.pumps_wanted:
                self._emit("pumps_hot", kettle=k.id, limit=k.pump_max_c)
            if k.mode == "autotune" and k.autotune and k.autotune.finished:
                self._autotune_finished(k)
        self.process_s += dt
        if self.process_s >= self._next_history:
            self._next_history = self.process_s + self.HISTORY_EVERY_S
            for k in self.kettles.values():
                self.history[k.id].append(self._history_point(k))
        if self.session and self.session.active and self.process_s >= self._next_log:
            self._next_log = self.process_s + self.LOG_EVERY_S
            self._write_log_row()

    def _autotune_finished(self, k: Kettle) -> None:
        at = k.autotune
        if at.state == "done":
            g = at.result.to_dict()  # rounded, so the values read well in the UI
            self._save_gains(k, g["kp"], g["ki"], g["kd"])
            # Keep holding the tuning temperature with the new values; the brewer decides what's next.
            k.set_auto(at.target)
            self._emit("autotune_done", kettle=k.id, target=at.target, **at.result.to_dict())
        else:
            k.set_off()
            self._emit("autotune_failed", kettle=k.id, reason=at.error or "unknown")

    def _history_point(self, k: Kettle) -> list:
        return [round(self.process_s, 1),
                None if k.temp is None else round(k.temp, 2),
                k.target if k.mode in ("auto", "autotune") else None,
                round(k.output, 1)]

    # --- events ----------------------------------------------------------
    def _emit(self, type_: str, **data) -> None:
        if type_ == "session_done" and self.session:
            self.brewfather.on_session_event("done", self.session.recipe)
        self._event_id += 1
        now = time.time()
        self.events.append({"id": self._event_id, "type": type_, "time": now, **data})
        log.info("event %s %s", type_, data)
        if self.brew_log.current is not None:
            ts = self.brew_log.clock(self.process_s)
            self.brew_log.event(type_, ts, data)
            if type_ in ("session_done", "session_stopped"):
                brew_id = self.brew_log.finish("done" if type_ == "session_done" else "stopped", ts)
                if type_ == "session_done" and brew_id:
                    self.brewfather.queue_brew_log(brew_id)

    # --- session persistence & logging ----------------------------------
    def _persist_session(self, force: bool = False) -> None:
        self._last_persist = time.monotonic()
        try:
            if self.session and self.session.active:
                tmp = self._session_path.with_suffix(".tmp")
                tmp.write_text(json.dumps({**self.session.to_dict(), "log_id": self.brew_log.current_id}),
                               encoding="utf-8")
                tmp.replace(self._session_path)
            elif self._session_path.exists():
                self._session_path.unlink()
        except OSError:
            log.exception("Could not save session state")

    def _restore_session(self) -> None:
        if not self._session_path.exists():
            return
        try:
            d = json.loads(self._session_path.read_text(encoding="utf-8"))
            s = Session.from_dict(d, self._emit)
            if s.active and s.kettle_id in self.kettles:
                # Never resume heating on its own after a restart: wait for the brewer.
                s.state = "paused"
                s.recovered = True
                self.session = s
                if self.brew_log.resume(d.get("log_id"), self.process_s):
                    self._last_brew_id = d.get("log_id")
                self._emit("session_recovered", name=s.recipe["name"])
        except Exception:
            log.exception("Could not restore previous session")

    def _write_log_row(self) -> None:
        s = self.session
        k = self.kettles[s.kettle_id]
        self.brew_log.sample(self.process_s, k.temp, k.target if k.mode == "auto" else None, k.output,
                             any(p.is_on for p in k.pumps), s.step["name"] if s.step else "",
                             s.phase if s.state == "running" else s.state)

    def stream_sample(self) -> dict | None:
        """One reading for the Brewfather Custom Stream (called from its worker thread)."""
        with self.lock:
            s = self.session
            k = self.kettles[s.kettle_id] if s and s.active else self.main_kettle
            if k.temp is None:
                return None
            sample = {"temp": round(k.temp, 2), "_brewing": bool(s and s.active),
                      "device_state": "heating" if k.output > 0 else ("on" if k.mode != "off" else "off")}
            if k.mode == "auto" and k.target is not None:
                sample["temp_target"] = k.target
            if s and s.active:
                sample["beer"] = s.recipe.get("name", "")[:60]
                if s.step:
                    sample["comment"] = s.step["name"][:60]
            return sample

    # --- snapshot --------------------------------------------------------
    def snapshot(self) -> dict:
        kettle_pumps = {p.id for k in self.kettles.values() for p in k.pumps}
        return {
            "version": __version__,
            "donate_url": DONATE_URL,
            "seq": self.seq,
            "name": self.name,
            "brewer": self.brewer_id,
            "simulate": self.simulate,
            "speed": self.speed,
            "language": self.language,
            "welcome": self.welcome,
            "temp_unit": self.temp_unit,
            "time": time.time(),
            "process_s": round(self.process_s, 1),
            "kettles": [k.snapshot() for k in self.kettles.values()],
            "switches": [{"id": s.id, "name": s.name, "kind": s.kind, "on": s.is_on,
                          "kettle_pump": s.id in kettle_pumps}
                         for s in self.hw.switches.values()],
            "contactor": ({"id": self.hw.contactor.id, "name": self.hw.contactor.name,
                           "on": self.hw.contactor.is_on} if self.hw.contactor else None),
            "sensors": [{"id": s.id, "name": s.name, "driver": type(s).__name__}
                        for s in self.hw.sensors.values()],
            "session": (self.session.snapshot(self.kettles.get(self.session.kettle_id))
                        if self.session else None),
            "faults": self.safety.snapshot(),
            # The brew log entry of the running (or last finished) brew, for the done screen.
            "brew_log_id": self.brew_log.current_id or self._last_brew_id,
            "network": self.network.status(),
            "pro": self.license.has("brewfather"),
            "events": list(self.events)[-20:],
            "sim": ({kid: {"dry": sk.dry, "disconnected": sk.sensor_disconnected,
                           "water_c": round(sk.water_c, 2)}
                     for kid, sk in self.hw.world.kettles.items()} if self.hw.world else None),
        }

    def history_for(self, kettle_id: str) -> list:
        with self.lock:
            if kettle_id not in self.history:
                raise CommandError(f"Unknown kettle '{kettle_id}'")
            return list(self.history[kettle_id])

    # --- commands --------------------------------------------------------
    def _kettle(self, kid: str) -> Kettle:
        k = self.kettles.get(kid)
        if k is None:
            raise CommandError(f"Unknown kettle '{kid}'")
        return k

    def _manual_override(self, kettle: Kettle) -> None:
        if self.session and self.session.state == "running" and self.session.kettle_id == kettle.id:
            self.session.pause(kettle)
            self._emit("manual_override")

    def kettle_command(self, kid: str, mode: str | None = None, target: float | None = None,
                       power: float | None = None, pumps: bool | None = None) -> None:
        with self.lock:
            k = self._kettle(kid)
            self._manual_override(k)
            if mode == "off":
                k.set_off()
            elif mode == "auto" or (mode is None and target is not None):
                if target is None:
                    target = k.target if k.target is not None else (k.temp or 20.0)
                if not 0 <= float(target) <= 100:
                    raise CommandError("Target must be between 0 and 100 °C")
                k.set_auto(float(target))
            elif mode == "power" or (mode is None and power is not None):
                k.set_power(k.manual_power if power is None else float(power))
            elif mode is not None:
                raise CommandError(f"Unknown mode '{mode}'")
            if pumps is not None:
                k.force_pumps(bool(pumps))
                k.pump_cycle_enabled = False

    def start_autotune(self, kid: str, target: float, power: float | None = None) -> None:
        """Find PID values for a kettle with a relay test around ``target`` (see control/autotune.py)."""
        with self.lock:
            k = self._kettle(kid)
            if self.session and self.session.active:
                raise CommandError("Finish or stop the brew before running autotune")
            if k.locked:
                raise CommandError("Acknowledge the safety fault first")
            if k.temp is None:
                raise CommandError("No temperature from the sensor")
            try:
                target = float(target)
                power = 100.0 if power is None else float(power)
            except (TypeError, ValueError):
                raise CommandError("Autotune temperature and power must be numbers") from None
            if target > min(k.boil_detect_c - 5.0, k.max_temp_c - 7.0):
                raise CommandError("Autotune temperature is too close to the boil or the max temperature")
            try:
                k.start_autotune(target, power)
            except AutotuneError as exc:
                raise CommandError(str(exc)) from None
            self._emit("autotune_started", kettle=k.id, target=target)

    def cancel_autotune(self, kid: str) -> None:
        with self.lock:
            k = self._kettle(kid)
            if k.mode != "autotune":
                raise CommandError("Autotune isn't running")
            k.set_off()

    def _save_gains(self, k: Kettle, kp: float, ki: float, kd: float) -> None:
        k.pid.set_gains(kp, ki, kd)
        saved = self.settings.get(self._pid_key, {})
        saved[k.id] = {"kp": kp, "ki": ki, "kd": kd}
        self.settings.set(self._pid_key, saved)

    def set_switch(self, sid: str, on: bool) -> None:
        with self.lock:
            sw = self.hw.switches.get(sid)
            if sw is None:
                raise CommandError(f"Unknown actor '{sid}'")
            if on and any(k.pumps_hot and sw in k.pumps for k in self.kettles.values()):
                raise CommandError("The pumps are stopped because the wort is too hot for them")
            sw.set(on)

    def emergency_stop(self) -> None:
        with self.lock:
            if self.session and self.session.active:
                self.brew_log.event("emergency_stop", self.brew_log.clock(self.process_s), {})
                self.session.stop(self.kettles[self.session.kettle_id])
            for k in self.kettles.values():
                k.all_off()
            self.contactor.open()
            for s in self.hw.switches.values():
                s.set(False)
            self._emit("emergency_stop")
            self._persist_session(force=True)

    def acknowledge_faults(self) -> list[str]:
        with self.lock:
            return self.safety.acknowledge()

    def start_session(self, recipe_id: str, kettle_id: str | None = None) -> None:
        with self.lock:
            if self.session and self.session.active:
                raise CommandError("A brew is already running. Stop it first.")
            recipe = self.recipes.get(recipe_id)
            if recipe is None:
                raise CommandError(f"Unknown recipe '{recipe_id}'")
            kid = kettle_id or self.main_kettle.id
            if self._kettle(kid).mode == "autotune":
                raise CommandError("Autotune is running. Cancel it or let it finish first.")
            if self.brew_log.current is not None:  # a previous brew that was never closed
                self.brew_log.finish("interrupted")
            self.session = Session(recipe, kid, self._emit)
            self._next_log = self.process_s
            self._last_brew_id = self.brew_log.start(
                self.session, {"id": self.brewer_id, "name": self.name}, self.process_s)
            self._emit("session_started", name=recipe["name"])
            self.brewfather.on_session_event("started", recipe)
            self._persist_session(force=True)

    def session_command(self, action: str) -> None:
        with self.lock:
            s = self.session
            if not s or not s.active:
                if action == "clear":
                    self.session = None
                    self._persist_session(force=True)
                    return
                raise CommandError("No brew is running")
            k = self.kettles[s.kettle_id]
            step = s.step["name"] if s.step else ""
            if action == "pause":
                if s.state == "running":
                    self._emit("brew_paused", step=step)
                s.pause(k)
            elif action == "resume":
                if s.state == "paused":
                    self._emit("brew_resumed", step=step)
                s.resume()
            elif action == "next":
                self._emit("step_skipped", step=step)
                s.next(k)
            elif action == "confirm":
                if s.step and s.step["type"] == "action":
                    self._emit("step_confirmed", step=step)
                if not s.confirm(k):
                    raise CommandError("This step doesn't need confirming")
            elif action == "stop":
                s.stop(k)
            else:
                raise CommandError(f"Unknown action '{action}'")
            self._persist_session(force=True)

    def import_beerxml(self, xml_text: str) -> list[dict]:
        imported = []
        for r in parse_beerxml(xml_text, lang=self.language):
            imported.append(self.recipes.save(r, overwrite=False))
        return imported

    # --- brew log & export ----------------------------------------------------
    # The brew log has its own lock; none of this needs the brewery lock (and the USB copy
    # must never hold it: a slow stick would stall the control loop).
    def brew_logs(self) -> dict:
        return {"brews": self.brew_log.list(), "keep": self.brew_log.keep,
                "current": self.brew_log.current_id, "pro": self.license.has("brewfather"),
                "brewfather_configured": self.brewfather.configured}

    def brew_log_detail(self, brew_id: str) -> dict:
        try:
            d = self.brew_log.detail(brew_id)
        except BrewLogError as exc:
            raise CommandError(str(exc)) from None
        d["sync"] = self.brewfather.log_sync_info(d)
        return d

    def update_brew_log(self, brew_id: str, data: dict) -> dict:
        try:
            meta = self.brew_log.update(brew_id, data)
        except BrewLogError as exc:
            raise CommandError(str(exc)) from None
        if data.get("send") and meta.get("measurements"):
            self.brewfather.queue_brew_log(brew_id)
        return self.brew_log.summary(meta)

    def delete_brew_log(self, brew_id: str) -> bool:
        try:
            return self.brew_log.delete(brew_id)
        except BrewLogError as exc:
            raise CommandError(str(exc)) from None

    def _export_ids(self, ids) -> list[str]:
        known = self.brew_log.all_ids()
        if ids in (None, "all", []):
            return known
        if not isinstance(ids, list):
            raise CommandError("Give a list of brews, or \"all\"")
        missing = [i for i in ids if i not in known]
        if missing:
            raise CommandError(f"Unknown brew: {missing[0]}")
        return [i for i in known if i in ids]  # newest first, no duplicates

    def usb_drives(self) -> list[dict]:
        return self.usb.list()

    def export_to_usb(self, device: str, ids=None) -> dict:
        """Copy brews to a USB stick as BurPi/brew-logs/<brew>.zip, then make it safe to pull out."""
        ids = self._export_ids(ids)
        if not ids:
            raise CommandError("There are no brews to export yet")
        if not self._usb_busy.acquire(blocking=False):
            raise CommandError("An export is already running")
        try:
            try:
                root, ours = self.usb.mount(str(device))
            except UsbError as exc:
                raise CommandError(str(exc)) from None
            written, error = [], None
            try:
                target = root / "BurPi" / "brew-logs"
                target.mkdir(parents=True, exist_ok=True)
                for brew_id in ids:
                    free = free_bytes(target)
                    if free is not None and free < 5_000_000:
                        error = "The USB stick is full"
                        break
                    tmp = target / f".{brew_id}.zip.tmp"
                    with tmp.open("wb") as f:
                        self.brew_log.write_zip([brew_id], f)
                    tmp.replace(target / f"{brew_id}.zip")
                    written.append(brew_id)
            except OSError as exc:
                log.warning("USB export failed: %s", exc)
                error = "Could not write to the USB stick" + (f": {exc.strerror}" if exc.strerror else "")
            finally:
                safe = self.usb.finish(str(device), ours)
        finally:
            self._usb_busy.release()
        if error and not written:
            raise CommandError(error)
        with self.lock:
            self._emit("usb_export", count=len(written))
        return {"written": len(written), "folder": "BurPi/brew-logs", "safe_to_remove": safe,
                "error": error}

    def send_brew_log(self, brew_id: str, status: str | None = None) -> dict:
        return self.brewfather.send_brew_log(brew_id, status=status)

    def update_settings(self, data: dict) -> None:
        with self.lock:
            if "language" in data:
                if data["language"] not in LANGUAGES:
                    raise CommandError(f"Unsupported language: {data['language']!r}")
                self.language = data["language"]
                self.settings.set("language", self.language)
            if "temp_unit" in data:
                if data["temp_unit"] not in ("C", "F"):
                    raise CommandError("Temperature unit must be 'C' or 'F'")
                self.temp_unit = data["temp_unit"]
                self.settings.set("temp_unit", self.temp_unit)
            if "pid" in data:
                for kid, g in data["pid"].items():
                    k = self._kettle(kid)
                    try:
                        kp, ki, kd = float(g["kp"]), float(g["ki"]), float(g["kd"])
                    except (KeyError, TypeError, ValueError):
                        raise CommandError("PID values must be numbers") from None
                    if min(kp, ki, kd) < 0:
                        raise CommandError("PID values can't be negative")
                    self._save_gains(k, kp, ki, kd)

    # --- software updates -------------------------------------------------
    @property
    def update_channel(self) -> str:
        default = self.config.get("update", {}).get("channel", "stable")
        ch = self.settings.get("update_channel", default)
        return ch if ch in CHANNELS else "stable"

    def update_info(self, refresh: bool = False) -> dict:
        return self.updater.check(self.update_channel, force=refresh)

    def set_update_channel(self, channel: str) -> None:
        if channel not in CHANNELS:
            raise CommandError(f"Channel must be one of {', '.join(CHANNELS)}")
        with self.lock:
            self.settings.set("update_channel", channel)

    def request_update(self, tag: str) -> None:
        with self.lock:
            if self.session and self.session.active:
                raise CommandError("Finish or stop the brew before updating")
            # A kettle that waits for the main contactor to close is about to heat.
            if any(k.output > 0 or k.mode == "autotune" or (k.mode != "off" and not k.power_ready)
                   for k in self.kettles.values()):
                raise CommandError("Switch the heaters off before updating")
        try:
            self.updater.request_install(tag)
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        self._emit("update_requested", tag=tag)

    def sim_command(self, kid: str, dry: bool | None = None, disconnected: bool | None = None,
                    water_c: float | None = None) -> None:
        with self.lock:
            if not self.hw.world:
                raise CommandError("Not running in simulator mode")
            sk = self.hw.world.kettles.get(kid)
            if sk is None:
                raise CommandError(f"Unknown kettle '{kid}'")
            if dry is not None:
                sk.dry = bool(dry)
            if disconnected is not None:
                sk.sensor_disconnected = bool(disconnected)
            if water_c is not None:
                sk.water_c = sk.sensor_c = float(water_c)
