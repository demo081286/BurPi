import json
import threading
import urllib.request
from pathlib import Path

import pytest

from burpi.access import AccessPolicy
from burpi.app import Brewery, CommandError
from burpi.brew.beerxml import parse_beerxml
from burpi.brew.recipe import validate_recipe
from burpi.config import load_config
from burpi.hal.sensors import rtd_resistance_to_c
from burpi.server import make_server

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "config" / "braumeister-plus-50.toml"


@pytest.fixture
def brewery(tmp_path):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    yield b
    b.close()


def run(b, seconds, dt=1.0):
    for _ in range(int(seconds / dt)):
        b.tick(dt)


def test_profiles_load():
    for p in (ROOT / "config").glob("*.toml"):
        load_config(p)


def test_rtd_conversion():
    assert rtd_resistance_to_c(1000.0, 1000.0) == pytest.approx(0.0, abs=0.01)
    assert rtd_resistance_to_c(1385.06, 1000.0) == pytest.approx(100.0, abs=0.05)
    assert rtd_resistance_to_c(1251.60, 1000.0) == pytest.approx(65.0, abs=0.05)
    assert rtd_resistance_to_c(960.86, 1000.0) == pytest.approx(-10.0, abs=0.1)


def test_pid_heats_and_holds(brewery):
    k = brewery.main_kettle
    brewery.kettle_command("main", mode="auto", target=65, pumps=True)
    run(brewery, 90 * 60)
    temps = []
    for _ in range(20 * 60):
        brewery.tick(1.0)
        temps.append(brewery.hw.world.kettles["main"].water_c)
    assert max(temps) < 65.8
    assert min(temps) > 64.4
    assert 5 < k.output < 50  # holding needs some, but not much, power


def test_full_brew_day(brewery):
    brewery.start_session("simple-pale-ale")
    events = lambda: [e["type"] for e in brewery.events]
    run(brewery, 90 * 60)
    s = brewery.session
    assert s.step["type"] == "action" and "action_required" in events()
    brewery.session_command("confirm")
    run(brewery, 3 * 3600)
    assert s.step["name"] == "Lift the grain basket"
    brewery.session_command("confirm")
    run(brewery, 3 * 3600)
    hops = [e for e in brewery.events if e["type"] == "hop_addition"]
    assert [h["name"] for h in hops] == ["Magnum", "Cascade", "Citra"]
    assert s.step["type"] == "cool"
    brewery.sim_command("main", water_c=19)
    run(brewery, 120)
    assert s.state == "done"
    assert brewery.main_kettle.output == 0
    assert not any(p.is_on for p in brewery.main_kettle.pumps)
    logs = brewery.brew_log.list()
    assert len(logs) == 1 and logs[0]["result"] == "done"
    assert (brewery.data_dir / "brews" / logs[0]["id"] / "samples.csv").exists()


def test_pause_then_manual_control_wins(brewery):
    brewery.start_session("bohemian-pilsner")
    run(brewery, 60)
    brewery.kettle_command("main", mode="power", power=10)
    assert brewery.session.state == "paused"
    run(brewery, 30)
    assert brewery.main_kettle.mode == "power" and brewery.main_kettle.output == 10


def test_sensor_fault_locks_heaters(brewery):
    brewery.kettle_command("main", mode="power", power=100)
    run(brewery, 10)
    brewery.sim_command("main", disconnected=True)
    run(brewery, 5)
    assert brewery.main_kettle.locked and brewery.main_kettle.output == 0
    assert brewery.safety.snapshot()[0]["code"] == "sensor_fault"
    assert brewery.acknowledge_faults() == ["sensor_fault"]  # cause still there
    brewery.sim_command("main", disconnected=False)
    run(brewery, 2)
    assert brewery.acknowledge_faults() == []
    run(brewery, 2)
    assert not brewery.main_kettle.locked


def test_dry_fire_detected(brewery):
    brewery.kettle_command("main", mode="power", power=100)
    brewery.sim_command("main", dry=True)
    run(brewery, 11 * 60)
    assert any(f["code"] == "no_temp_rise" for f in brewery.safety.snapshot())
    assert brewery.main_kettle.output == 0


def test_session_survives_restart(tmp_path):
    cfg = load_config(PROFILE)
    b = Brewery(cfg, simulate=True, data_dir=tmp_path)
    b.start_session("bohemian-pilsner")
    run(b, 600)
    b.close()
    b2 = Brewery(cfg, simulate=True, data_dir=tmp_path)
    assert b2.session.state == "paused" and b2.session.recovered
    run(b2, 30)
    assert b2.main_kettle.output == 0  # never heats on its own after restart
    b2.close()


def test_recipe_validation():
    with pytest.raises(ValueError):
        validate_recipe({"name": "x", "steps": [{"type": "rest", "target": 200, "minutes": 5}]})
    r = validate_recipe({"name": "Ølø Ale", "steps": [{"type": "boil", "minutes": 60,
                                                       "hops": [{"name": "a", "minutes": 5},
                                                                {"name": "b", "minutes": 60}]}]})
    assert r["id"] == "olo-ale"
    assert [h["name"] for h in r["steps"][0]["hops"]] == ["b", "a"]


BEERXML = """<?xml version="1.0"?><RECIPES><RECIPE><NAME>Test IPA</NAME><BATCH_SIZE>23</BATCH_SIZE>
<BOIL_TIME>60</BOIL_TIME><STYLE><NAME>IPA</NAME></STYLE>
<HOPS><HOP><NAME>Columbus</NAME><AMOUNT>0.02</AMOUNT><USE>Boil</USE><TIME>60</TIME></HOP>
<HOP><NAME>Mosaic</NAME><AMOUNT>0.05</AMOUNT><USE>Dry Hop</USE><TIME>4320</TIME></HOP>
<HOP><NAME>Citra</NAME><AMOUNT>0.03</AMOUNT><USE>Aroma</USE><TIME>0</TIME></HOP></HOPS>
<MASH><MASH_STEPS><MASH_STEP><NAME>Saccharification</NAME><STEP_TEMP>66</STEP_TEMP><STEP_TIME>60</STEP_TIME></MASH_STEP>
<MASH_STEP><NAME>Mash Out</NAME><STEP_TEMP>76</STEP_TEMP><STEP_TIME>10</STEP_TIME></MASH_STEP></MASH_STEPS></MASH>
</RECIPE></RECIPES>"""


def test_beerxml_import(brewery):
    [r] = parse_beerxml(BEERXML, lang="en")
    assert [s["type"] for s in r["steps"]] == ["heat", "action", "rest", "rest", "action", "boil", "cool"]
    boil = r["steps"][5]
    assert [h["name"] for h in boil["hops"]] == ["Columbus", "Citra (Flameout)"]
    saved = brewery.import_beerxml(BEERXML)
    assert saved[0]["id"] == "test-ipa"


def test_http_api(brewery):
    server = make_server(brewery, "127.0.0.1", 0)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    brewery.start()
    base = f"http://127.0.0.1:{port}"

    def call(path, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, method=method or ("POST" if data else "GET"),
                                     headers={"Content-Type": "application/json", "X-BurPi": "1"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        assert call("/api/state")[1]["kettles"][0]["id"] == "main"
        assert len(call("/api/recipes")[1]) == 3
        st, snap = call("/api/session/start", {"recipe_id": "water-test"})
        assert st == 200 and snap["session"]["state"] == "running"
        st, err = call("/api/session/start", {"recipe_id": "water-test"})
        assert st == 400 and "already" in err["error"]
        st, snap = call("/api/stop", {})
        assert snap["session"]["state"] == "stopped"
        assert call("/api/nope")[0] == 404
        with urllib.request.urlopen(base + "/", timeout=5) as r:
            assert b"BurPi" in r.read()
        with urllib.request.urlopen(base + "/api/stream", timeout=5) as r:
            r.readline()
            r.readline()
            line = r.readline()
            assert line.startswith(b"data: ")
    finally:
        server.shutting_down = True
        server.shutdown()
        server.server_close()


def test_unknown_commands(brewery):
    with pytest.raises(CommandError):
        brewery.session_command("pause")
    with pytest.raises(CommandError):
        brewery.kettle_command("nope", mode="off")


def test_access_policy():
    a = AccessPolicy({"allowed_networks": ["100.64.0.0/10"], "allowed_hosts": ["brewery.home"]})
    for ip in ("127.0.0.1", "192.168.1.20", "10.0.0.5", "172.20.1.1", "fe80::1", "fd12::3",
               "::ffff:192.168.1.20", "100.101.102.103"):
        assert a.client_allowed(ip), ip
    for ip in ("8.8.8.8", "2a00:1450::1", "0.0.0.0", "garbage"):
        assert not a.client_allowed(ip), ip
    for host in ("192.168.1.50:8080", "[fe80::1]:8080", "localhost:8080", "burpi.local:8080",
                 "brewery.home", "pi.home.arpa", None):
        assert a.host_allowed(host), host
    for host in ("evil.example.com", "burpi.local.evil.com:8080"):
        assert not a.host_allowed(host), host
    ok = {"Host": "192.168.1.50:8080", "X-BurPi": "1", "Origin": "http://192.168.1.50:8080"}
    assert a.check("POST", "192.168.1.20", ok) is None
    assert a.check("GET", "192.168.1.20", {"Host": "192.168.1.50:8080"}) is None
    no_header = {k: v for k, v in ok.items() if k != "X-BurPi"}
    assert "header" in a.check("POST", "192.168.1.20", no_header)
    assert "Cross-site" in a.check("POST", "192.168.1.20", {**ok, "Origin": "http://evil.example.com"})
    assert "Cross-site" in a.check("DELETE", "192.168.1.20", {**ok, "Origin": "null"})
    assert "local network" in a.check("GET", "8.8.8.8", ok)


def test_http_refuses_cross_site_and_rebinding(brewery):
    server = make_server(brewery, "127.0.0.1", 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def post(headers, path="/api/kettles/main", body=b'{"mode": "power", "power": 100}'):
        req = urllib.request.Request(base + path, data=body, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        # What a malicious web page can make a browser send: a "simple" text/plain POST.
        assert post({"Content-Type": "text/plain", "Origin": "http://evil.example.com"}) == 403
        assert post({"Content-Type": "text/plain"}) == 403
        # DNS rebinding: same origin from the browser's view, but a foreign Host name.
        assert post({"X-BurPi": "1", "Host": "evil.example.com"}) == 403
        req = urllib.request.Request(base + "/api/state", headers={"Host": "evil.example.com"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        assert e.value.code == 403
        assert brewery.main_kettle.mode == "off"
        # The BurPi UI itself (same origin, with the header) works.
        assert post({"X-BurPi": "1", "Origin": base, "Content-Type": "application/json"}) == 200
        assert brewery.main_kettle.mode == "power"
    finally:
        server.shutting_down = True
        server.shutdown()
        server.server_close()


def test_total_time_includes_heating(brewery):
    k = brewery.main_kettle
    brewery.start_session("simple-pale-ale")
    brewery.tick(1.0)
    s = brewery.session
    timed = s.remaining_total_s()
    with_heat = s.remaining_total_s(k)
    # 50 L from ~14 °C with 3.2 kW is well over half an hour of heating to mash and boil.
    assert with_heat - timed > 30 * 60
    assert brewery.snapshot()["session"]["remaining_total_s"] == round(with_heat)
    run(brewery, 20 * 60)
    assert k.measured_rate and k.measured_rate > 0
    # The estimate goes down as the kettle heats.
    assert s.remaining_total_s(k) < with_heat - 15 * 60


def test_pause_holds_the_current_temperature(brewery):
    k = brewery.main_kettle
    brewery.start_session("simple-pale-ale")
    run(brewery, 5 * 60)
    assert brewery.session.phase == "heating" and k.output > 50
    t_pause = k.temp
    brewery.session_command("pause")
    assert k.mode == "auto" and k.target == pytest.approx(t_pause, abs=0.1)
    run(brewery, 20 * 60)
    assert brewery.hw.world.kettles["main"].water_c < t_pause + 1.5  # stopped climbing
    brewery.session_command("resume")
    brewery.tick(1.0)
    assert k.target == brewery.session.step["target"]
