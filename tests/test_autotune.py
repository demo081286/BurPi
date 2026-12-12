import json
import math
import random
import threading
import urllib.request
from pathlib import Path

import pytest

from burpi.app import Brewery, CommandError
from burpi.config import load_config
from burpi.control.autotune import AutotuneError, RelayAutotune, gains_from
from burpi.control.pid import PID
from burpi.hal.simulator import SimHeater, SimKettle, SimSwitch
from burpi.server import make_server

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "config" / "braumeister-plus-50.toml"


@pytest.fixture
def brewery(tmp_path):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    yield b
    b.close()


def run_until(b, cond, limit_s, dt=1.0):
    for _ in range(int(limit_s / dt)):
        b.tick(dt)
        if cond():
            return True
    return False


class LaggyKettle(SimKettle):
    """A harder kettle than the built-in simulator: the element's heat reaches the water through a
    first-order lag (element mass, mixing) and the sensor reads in DS18B20 steps of 1/16 °C."""

    def __init__(self, lag_s: float, **kwargs):
        super().__init__(**kwargs)
        self.lag_s = lag_s
        self.effective_pct = 0.0

    def step(self, dt):
        h = self.heaters[0]
        wanted = h.power
        self.effective_pct += (wanted - self.effective_pct) * (1 - math.exp(-dt / self.lag_s))
        h._power = self.effective_pct
        super().step(dt)
        h._power = wanted

    def read_sensor(self):
        return round(super().read_sensor() * 16) / 16


def make_kettle(lag_s, volume_l, watts, loss):
    k = LaggyKettle(lag_s, volume_l=volume_l, loss_w_per_k=loss, ambient_c=18.0)
    h = SimHeater("h", "Element", watts)
    pump = SimSwitch("p", "Pump")
    pump.set(True)
    k.heaters.append(h)
    k.pumps.append(pump)
    return k, h


@pytest.mark.parametrize("lag_s,volume_l,watts,loss", [(60, 50, 3200, 12), (30, 35, 2500, 18), (90, 20, 1800, 10)])
def test_relay_autotune_finds_gains_that_hold(lag_s, volume_l, watts, loss):
    random.seed(1)
    k, h = make_kettle(lag_s, volume_l, watts, loss)
    at = RelayAutotune(65.0)
    for _ in range(4 * 3600):
        h.set_power(at.update(k.read_sensor(), 1.0))
        k.step(1.0)
        if at.finished:
            break
    assert at.state == "done", at.error
    r = at.result
    assert r.kd == 0 and r.kp > 0 and r.ki > 0
    assert 60 < r.tu_s < 1800
    # Once warm, the relay settles well below full power.
    assert at.cycles[-1].out_high < 100

    # The tuned values heat from cold and hold a mash rest without real overshoot.
    pid = PID(r.kp, r.ki, r.kd)
    k.water_c = k.sensor_c = 20.0
    k.effective_pct = 0.0
    temps = []
    for _ in range(150 * 60):
        h.set_power(pid.update(65.0, k.read_sensor(), 1.0))
        k.step(1.0)
        temps.append(k.water_c)
    assert max(temps) < 65.5
    assert min(temps[-30 * 60:]) > 64.7


def test_gains_formula():
    kp, ki, kd = gains_from(96.0, 600.0)
    assert kp == pytest.approx(30.0)
    assert ki == pytest.approx(30.0 / (2.2 * 600.0))
    assert kd == 0


def test_relay_switches_with_hysteresis():
    at = RelayAutotune(65.0, min_switch_s=0)
    assert at.update(50.0, 1) == 100.0           # heating up at full power
    assert at.update(65.2, 1) == 100.0           # inside the band: keep going
    assert at.update(65.3, 1) == 0.0             # above the band: low
    assert at.state == "tuning"
    assert at.update(64.8, 1) == 0.0
    assert at.update(64.7, 1) > 0                # below the band: high again


def test_relay_gives_up_safely():
    at = RelayAutotune(65.0)
    assert at.update(None, 1) == 0.0 and at.error == "sensor"
    at = RelayAutotune(65.0)
    assert at.update(71.0, 1) == 0.0 and at.error == "overshoot"
    at = RelayAutotune(65.0, max_duration_s=10)
    for _ in range(11):
        out = at.update(40.0, 1)
    assert out == 0.0 and at.error == "timeout"
    with pytest.raises(AutotuneError):
        RelayAutotune(98.0)
    with pytest.raises(AutotuneError):
        RelayAutotune(65.0, out_max=5)


def test_brewery_autotune_saves_and_holds(brewery, tmp_path):
    k = brewery.main_kettle
    brewery.kettle_command("main", pumps=True)
    brewery.sim_command("main", water_c=62.0)
    brewery.tick(1.0)
    brewery.start_autotune("main", 65)
    assert k.mode == "autotune" and k.snapshot()["autotune"]["state"] == "heating"
    assert run_until(brewery, lambda: k.mode != "autotune", 4 * 3600)
    types = [e["type"] for e in brewery.events]
    assert "autotune_started" in types and "autotune_done" in types
    done = next(e for e in brewery.events if e["type"] == "autotune_done")
    assert k.mode == "auto" and k.target == 65
    assert k.pid.kp == pytest.approx(done["kp"], rel=1e-3) and k.pid.ki == pytest.approx(done["ki"], rel=1e-3)
    assert k.snapshot()["autotune"]["state"] == "done"
    saved = brewery.settings.get("pid")["main"]
    assert saved["kp"] == k.pid.kp

    # The new values are loaded the next time BurPi starts.
    brewery.close()
    again = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    try:
        assert again.main_kettle.pid.kp == k.pid.kp
    finally:
        again.close()


def test_autotune_stops_on_fault(brewery):
    k = brewery.main_kettle
    brewery.tick(1.0)
    brewery.start_autotune("main", 60)
    run_until(brewery, lambda: False, 30)
    assert k.output > 0
    brewery.sim_command("main", disconnected=True)
    assert run_until(brewery, lambda: k.mode != "autotune", 30)
    assert k.mode == "off" and k.output == 0
    assert all(h.power == 0 for h in k.heaters)
    failed = [e for e in brewery.events if e["type"] == "autotune_failed"]
    assert failed and failed[0]["reason"] in ("fault", "sensor")
    assert brewery.settings.get("pid") is None  # nothing saved


def test_manual_command_cancels_autotune(brewery):
    k = brewery.main_kettle
    brewery.tick(1.0)
    brewery.start_autotune("main", 60)
    brewery.kettle_command("main", mode="off")
    brewery.tick(1.0)
    assert k.mode == "off" and k.output == 0
    assert k.autotune.state == "failed" and k.autotune.error == "cancelled"

    brewery.start_autotune("main", 60)
    brewery.cancel_autotune("main")
    assert k.mode == "off"
    with pytest.raises(CommandError):
        brewery.cancel_autotune("main")

    brewery.start_autotune("main", 60)
    brewery.emergency_stop()
    assert k.mode == "off" and k.autotune.error == "cancelled"


def test_autotune_refusals(brewery):
    brewery.tick(1.0)
    with pytest.raises(CommandError):
        brewery.start_autotune("main", 96)   # too close to the boil
    with pytest.raises(CommandError):
        brewery.start_autotune("main", 20)
    with pytest.raises(CommandError):
        brewery.start_autotune("main", "warm")
    with pytest.raises(CommandError):
        brewery.start_autotune("nope", 65)

    brewery.start_session("water-test")
    with pytest.raises(CommandError):
        brewery.start_autotune("main", 65)
    brewery.session_command("stop")

    brewery.start_autotune("main", 65)
    with pytest.raises(CommandError):
        brewery.start_session("water-test")

    brewery.sim_command("main", disconnected=True)
    run_until(brewery, lambda: False, 5)
    with pytest.raises(CommandError):
        brewery.start_autotune("main", 65)  # locked by the sensor fault


def test_autotune_http(brewery):
    server = make_server(brewery, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    brewery.tick(1.0)
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-BurPi": "1"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        st, snap = post("/api/autotune/main", {"target": 64})
        assert st == 200 and snap["kettles"][0]["mode"] == "autotune"
        assert snap["kettles"][0]["autotune"]["target"] == 64
        st, snap = post("/api/autotune/main/cancel", {})
        assert st == 200 and snap["kettles"][0]["mode"] == "off"
        st, err = post("/api/autotune/main", {"target": 99})
        assert st == 400 and err["error"]
    finally:
        server.shutting_down = True
        server.shutdown()
        server.server_close()
