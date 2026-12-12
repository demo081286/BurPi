"""A brew session runs a recipe step by step on one kettle.

The session only decides *what* the kettle should do; the kettle and the
safety layer decide *how*. When paused, the session stops driving the kettle
entirely, so manual control from the UI always wins.
"""

from __future__ import annotations

import time
from typing import Callable

from ..control.kettle import Kettle

Emit = Callable[..., None]


class Session:
    def __init__(self, recipe: dict, kettle_id: str, emit: Emit | None = None):
        self.recipe = recipe
        self.kettle_id = kettle_id
        self.emit: Emit = emit or (lambda *a, **k: None)
        self.state = "running"  # running | paused | done | stopped
        self.index = 0
        self.phase = ""
        self.elapsed_s = 0.0
        self.hops_done: list[int] = []
        self.started_at = time.time()
        self.step_started_at = self.started_at
        self.recovered = False
        self._entered = False

    # --- helpers ---------------------------------------------------------
    @property
    def steps(self) -> list[dict]:
        return self.recipe["steps"]

    @property
    def step(self) -> dict | None:
        if 0 <= self.index < len(self.steps):
            return self.steps[self.index]
        return None

    @property
    def active(self) -> bool:
        return self.state in ("running", "paused")

    def _enter_step(self) -> None:
        s = self.step
        self._entered = True
        self.elapsed_s = 0.0
        self.hops_done = []
        self.step_started_at = time.time()
        t = s["type"]
        self.phase = {"heat": "heating", "rest": "heating", "action": "waiting_user",
                      "boil": "heating", "cool": "cooling"}[t]
        self.emit("step_started", index=self.index, name=s["name"], step_type=t)
        if t == "action":
            self.emit("action_required", index=self.index, name=s["name"], message=s.get("message", ""))

    def _advance(self, kettle: Kettle) -> None:
        self.index += 1
        if self.index >= len(self.steps):
            self.state = "done"
            self.phase = ""
            kettle.all_off()
            self.emit("session_done", name=self.recipe["name"])
        else:
            self._enter_step()

    # --- commands --------------------------------------------------------
    def pause(self, kettle: Kettle) -> None:
        if self.state != "running":
            return
        self.state = "paused"
        s = self.step
        # Pausing stops the heating where it is: the kettle holds the temperature it has now
        # (never more than the step's target), so a rest keeps protecting the mash while a
        # heat-up stops climbing. Boil and cooling switch the heaters off.
        if s and s["type"] in ("boil", "cool"):
            kettle.set_off()
        elif kettle.mode == "auto" and kettle.target is not None:
            if kettle.temp is None:
                kettle.set_off()
            else:
                kettle.set_auto(round(min(kettle.temp, kettle.target), 1))

    def resume(self) -> None:
        if self.state == "paused":
            self.state = "running"
            self.recovered = False

    def next(self, kettle: Kettle) -> None:
        if self.active:
            if not self._entered:
                self._enter_step()
            self._advance(kettle)

    def confirm(self, kettle: Kettle) -> bool:
        s = self.step
        if self.active and s and s["type"] == "action":
            if self.state == "paused":
                self.resume()
            self._advance(kettle)
            return True
        return False

    def stop(self, kettle: Kettle) -> None:
        if self.active:
            self.state = "stopped"
            kettle.all_off()
            self.emit("session_stopped", name=self.recipe["name"])

    # --- control ---------------------------------------------------------
    def tick(self, dt: float, kettle: Kettle) -> None:
        if self.state != "running":
            return
        if not self._entered:
            self._enter_step()
        s = self.step
        t = s["type"]
        pumps = s.get("pumps", False)

        if t in ("heat", "rest", "action"):
            if s.get("target") is not None:
                kettle.set_auto(s["target"])
            else:
                kettle.set_off()
            kettle.set_pumps(pumps, cycle=(t == "rest" and self.phase == "holding"))

        if t == "heat":
            if kettle.at_target():
                self.emit("target_reached", index=self.index, target=s["target"])
                self._advance(kettle)

        elif t == "rest":
            if self.phase == "heating" and kettle.at_target():
                self.phase = "holding"
                self.emit("target_reached", index=self.index, target=s["target"])
            if self.phase == "holding":
                self.elapsed_s += dt
                if self.elapsed_s >= s["minutes"] * 60:
                    self._advance(kettle)

        elif t == "boil":
            kettle.set_pumps(pumps)
            if self.phase == "heating":
                kettle.set_power(100)
                if kettle.is_boiling():
                    self.phase = "boiling"
                    self.emit("boil_started", index=self.index)
            if self.phase == "boiling":
                kettle.set_power(s.get("power", 85))
                self.elapsed_s += dt
                remaining = s["minutes"] * 60 - self.elapsed_s
                for i, hop in enumerate(s.get("hops", [])):
                    if i not in self.hops_done and remaining <= hop["minutes"] * 60 + 0.5:
                        self.hops_done.append(i)
                        self.emit("hop_addition", name=hop["name"], amount=hop["amount"],
                                  minutes=hop["minutes"])
                if remaining <= 0:
                    self._advance(kettle)

        elif t == "cool":
            kettle.set_off()
            kettle.set_pumps(pumps)
            if kettle.temp is not None and kettle.temp <= s["target"]:
                self.emit("cooled", target=s["target"])
                self._advance(kettle)

    # --- reporting -------------------------------------------------------
    def remaining_step_s(self) -> float | None:
        s = self.step
        if not s or "minutes" not in s:
            return None
        return max(0.0, s["minutes"] * 60 - self.elapsed_s)

    def remaining_total_s(self, kettle: Kettle | None = None) -> float:
        """Timed minutes left, plus (with a kettle) the time it takes to heat up to each target."""
        total = self.remaining_step_s() or 0.0
        for s in self.steps[self.index + 1:]:
            total += s.get("minutes", 0) * 60
        if kettle is not None:
            total += self.remaining_heat_s(kettle)
        return total

    def remaining_heat_s(self, kettle: Kettle) -> float:
        """Estimated heating time for the current step (if still heating) and all later ones."""
        s = self.step
        if not s or kettle.temp is None:
            return 0.0
        heating = self.phase == "heating" or (not self._entered and s["type"] in ("heat", "rest", "boil"))
        level = kettle.temp
        total = 0.0
        for i, st in enumerate(self.steps[self.index:]):
            if i == 0 and not heating:
                # Holding, boiling, cooling or waiting: no heating left in this step.
                if st["type"] == "boil":
                    level = max(level, kettle.boil_detect_c)
                elif st.get("target") is not None:
                    level = st["target"] if st["type"] != "cool" else min(level, st["target"])
                continue
            if st["type"] == "boil":
                total += kettle.heat_time_s(level, kettle.boil_detect_c)
                level = max(level, kettle.boil_detect_c)
            elif st["type"] == "cool":
                level = min(level, st["target"])  # cooling time isn't estimated
            elif st.get("target") is not None:
                total += kettle.heat_time_s(level, st["target"])
                level = max(level, st["target"])
        return total

    def next_hop(self) -> dict | None:
        s = self.step
        if not s or s["type"] != "boil":
            return None
        remaining = s["minutes"] * 60 - self.elapsed_s
        for i, hop in enumerate(s.get("hops", [])):
            if i not in self.hops_done:
                return {**hop, "in_s": max(0.0, remaining - hop["minutes"] * 60)}
        return None

    def snapshot(self, kettle: Kettle | None = None) -> dict:
        s = self.step
        return {
            "recipe": {"id": self.recipe.get("id"), "name": self.recipe["name"],
                       "style": self.recipe.get("style", ""), "source": self.recipe.get("source")},
            "steps": self.steps,
            "state": self.state,
            "index": self.index,
            "phase": self.phase,
            "elapsed_s": round(self.elapsed_s, 1),
            "remaining_step_s": self.remaining_step_s(),
            "remaining_total_s": round(self.remaining_total_s(kettle)),
            "next_hop": self.next_hop(),
            "hops_done": self.hops_done,
            "started_at": self.started_at,
            "step_started_at": self.step_started_at,
            "recovered": self.recovered,
            "kettle": self.kettle_id,
            "waiting_for_user": bool(s and s["type"] == "action" and self.active),
        }

    def to_dict(self) -> dict:
        return {"recipe": self.recipe, "kettle_id": self.kettle_id, "state": self.state,
                "index": self.index, "phase": self.phase, "elapsed_s": self.elapsed_s,
                "hops_done": self.hops_done, "started_at": self.started_at,
                "step_started_at": self.step_started_at, "entered": self._entered}

    @classmethod
    def from_dict(cls, d: dict, emit: Emit | None = None) -> "Session":
        s = cls(d["recipe"], d["kettle_id"], emit)
        s.state = d["state"]
        s.index = d["index"]
        s.phase = d["phase"]
        s.elapsed_s = d["elapsed_s"]
        s.hops_done = list(d.get("hops_done", []))
        s.started_at = d["started_at"]
        s.step_started_at = d.get("step_started_at", s.started_at)
        s._entered = d.get("entered", True)
        return s
