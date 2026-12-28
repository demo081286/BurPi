import json
import urllib.request
from pathlib import Path

import pytest

from burpi.app import CommandError
from burpi.brewers import BrewerError, BrewerStore, read_selection, validate_spec
from burpi.runtime import Runtime
from burpi.safeoff import actors_to_turn_off
from burpi.server import make_server

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "config" / "braumeister-plus-50.toml"

SPEC = {
    "name": "My 30 L kettle",
    "volume_l": 30,
    "sensor": {"driver": "ds18b20", "address": "28-0123456789ab"},
    "heaters": [{"name": "Element", "pin": 17, "watts": 2500}],
    "pumps": [{"name": "Pump", "pin": 22}],
}


@pytest.fixture
def runtime(tmp_path):
    rt = Runtime(SITE, data_dir=tmp_path, cli_simulate=False)
    yield rt
    rt.close()


def sim_runtime(tmp_path):
    # Choose the simulator first, like a fresh install with no hardware wired up.
    rt = Runtime(SITE, data_dir=tmp_path, cli_simulate=True)
    return rt


def test_list_has_builtins_and_site(tmp_path):
    store = BrewerStore(SITE, tmp_path)
    ids = [b["id"] for b in store.list()]
    assert ids[0] == "site"
    assert "builtin:generic-biab" in ids
    assert "builtin:braumeister-plus-50" not in ids  # it *is* the site profile here
    assert all("error" not in b for b in store.list())


def test_validate_spec_rejects_unsafe_input():
    assert validate_spec(SPEC)["heaters"][0]["watts"] == 2500
    bad = [
        {**SPEC, "name": ""},
        {**SPEC, "heaters": []},
        {**SPEC, "heaters": [{"pin": 17, "watts": 2000}], "pumps": [{"pin": 17}]},       # pin twice
        {**SPEC, "heaters": [{"pin": 4, "watts": 2000}]},                                # 1-wire pin
        {**SPEC, "sensor": {"driver": "max31865"}, "heaters": [{"pin": 10, "watts": 2000}]},  # SPI pin
        {**SPEC, "heaters": [{"pin": 40, "watts": 2000}]},
        {**SPEC, "max_temp_c": 150},
        {**SPEC, "boil_detect_c": 99, "max_temp_c": 95},
        {**SPEC, "sensor": {"driver": "thermocouple"}},
    ]
    for spec in bad:
        with pytest.raises(BrewerError):
            validate_spec(spec)


def test_create_edit_copy_delete(tmp_path):
    store = BrewerStore(SITE, tmp_path)
    bid = store.save(SPEC)
    assert bid == "custom:my-30-l-kettle"
    assert store.save(SPEC) == "custom:my-30-l-kettle-2"
    store.save({**SPEC, "volume_l": 35}, bid)
    assert store.spec(bid)["volume_l"] == 35
    profile = store.load_profile(bid)
    assert [a["pin"] for a in profile["actors"]] == [17, 22]
    copy = store.spec("builtin:generic-biab")
    assert copy["heaters"][0]["pin"] == 17 and copy["sensor"]["driver"] == "ds18b20"
    with pytest.raises(BrewerError):
        store.delete("builtin:generic-biab")
    with pytest.raises(BrewerError):
        store.save(SPEC, "builtin:generic-biab")
    with pytest.raises(BrewerError):
        store.load_profile("custom:../../etc/passwd")
    store.delete(bid)
    assert bid not in [b["id"] for b in store.list()]


def test_switch_to_simulator_and_back(tmp_path):
    rt = sim_runtime(tmp_path)
    try:
        assert rt.brewery.simulate and rt.brewery.brewer_id == "site"
        bid = rt.save(SPEC)["id"]
        info = rt.activate(bid, simulate=True)
        assert info["active"] == bid
        assert rt.brewery.name == "My 30 L kettle"
        assert rt.brewery.config["security"] == {"allowed_networks": [], "allowed_hosts": []}
        assert read_selection(tmp_path) == {"brewer": bid, "simulate": True}
        # PID gains are kept per brewer
        rt.brewery.update_settings({"pid": {"main": {"kp": 11, "ki": 0.1, "kd": 0}}})
        rt.activate("builtin:generic-biab", simulate=True)
        assert rt.brewery.main_kettle.pid.kp == 30.0
        rt.activate(bid, simulate=True)
        assert rt.brewery.main_kettle.pid.kp == 11
    finally:
        rt.close()
    # The choice survives a restart.
    rt = sim_runtime(tmp_path)
    try:
        assert rt.brewery.brewer_id == bid
    finally:
        rt.close()


def test_no_switch_while_heating_or_brewing(tmp_path):
    rt = sim_runtime(tmp_path)
    try:
        rt.brewery.kettle_command("main", mode="auto", target=50)
        with pytest.raises(CommandError):
            rt.activate("builtin:generic-biab", simulate=True)
        rt.brewery.kettle_command("main", mode="off")
        rt.brewery.start_session("simple-pale-ale")
        with pytest.raises(CommandError):
            rt.activate("builtin:generic-biab", simulate=True)
        assert rt.brewery.brewer_id == "site"
    finally:
        rt.close()


def test_failed_hardware_start_goes_back(tmp_path):
    # No Pi here: real GPIO/sensor drivers can't start, so BurPi must keep the old brewer running.
    rt = sim_runtime(tmp_path)
    rt.cli_simulate = False
    try:
        with pytest.raises(BrewerError):
            rt.activate("builtin:generic-biab", simulate=False)
        assert rt.brewery.brewer_id == "site" and rt.brewery.simulate
        assert read_selection(tmp_path).get("brewer", "site") == "site"
        rt.brewery.tick(1.0)  # still controlling
    finally:
        rt.close()


def test_broken_choice_falls_back_at_startup(tmp_path):
    (tmp_path / "brewer.json").write_text(json.dumps({"brewer": "custom:gone", "simulate": True}))
    rt = sim_runtime(tmp_path)
    try:
        assert rt.brewery.brewer_id == "site"
        assert rt.info()["error"]
    finally:
        rt.close()


def test_safeoff_covers_chosen_brewer(tmp_path):
    store = BrewerStore(SITE, tmp_path)
    bid = store.save({**SPEC, "heaters": [{"pin": 5, "watts": 2000}], "pumps": [{"pin": 22}], "active_high": False})
    (tmp_path / "brewer.json").write_text(json.dumps({"brewer": bid, "simulate": False}))
    actors = actors_to_turn_off(str(SITE), str(tmp_path))
    pins = {a["pin"]: a.get("active_high", True) for a in actors}
    assert set(pins) == {5, 22, 17, 27, 23, 24}
    assert pins[22] is False  # the chosen brewer's polarity wins for a shared pin
    assert {a["pin"] for a in actors_to_turn_off(str(SITE), None)} == {17, 27, 22, 23, 24}


def test_http_brewers(tmp_path):
    rt = sim_runtime(tmp_path)
    server = make_server(host="127.0.0.1", port=0, runtime=rt)
    import threading
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/api"

    def call(path, body=None, method=None):
        req = urllib.request.Request(base + path, method=method or ("POST" if body is not None else "GET"),
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-BurPi": "1"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    try:
        info = call("/brewers")
        assert info["active"] == "site" and info["simulate_forced"]
        bid = call("/brewers", SPEC)["id"]
        assert call(f"/brewers/{bid}")["name"] == SPEC["name"]
        assert call("/brewers/activate", {"brewer": bid, "simulate": True})["active"] == bid
        assert call("/state")["brewer"] == bid
        with pytest.raises(urllib.error.HTTPError) as e:
            call(f"/brewers/{bid}", method="DELETE")
        assert e.value.code == 400
        call("/brewers/activate", {"brewer": "site", "simulate": True})
        assert bid not in [b["id"] for b in call(f"/brewers/{bid}", method="DELETE")["brewers"]]
    finally:
        server.shutdown()
        server.server_close()
        rt.close()


def test_pumps_stop_when_too_hot(tmp_path):
    from burpi.app import Brewery
    from burpi.config import load_config

    b = Brewery(load_config(SITE), simulate=True, data_dir=tmp_path)
    try:
        k = b.main_kettle
        assert k.pump_max_c == 82
        b.kettle_command("main", pumps=True)
        b.sim_command("main", water_c=60)
        b.tick(1.0)
        assert all(p.is_on for p in k.pumps)
        b.sim_command("main", water_c=83)
        b.tick(1.0)
        assert k.pumps_hot and not any(p.is_on for p in k.pumps)
        with pytest.raises(CommandError):
            b.set_switch("pump_1", True)
        b.sim_command("main", water_c=81)  # inside the hysteresis band: stays off
        b.tick(1.0)
        assert not any(p.is_on for p in k.pumps)
        b.sim_command("main", water_c=79)
        b.tick(1.0)
        assert not k.pumps_hot and all(p.is_on for p in k.pumps)
    finally:
        b.close()


def test_custom_brewer_pump_limit(tmp_path):
    store = BrewerStore(SITE, tmp_path)
    bid = store.save({**SPEC, "pump_max_c": 85})
    assert store.load_profile(bid)["kettles"][0]["pump_max_c"] == 85
    assert "pump_max_c" not in store.load_profile(store.save({**SPEC, "pump_max_c": ""}))["kettles"][0]
    with pytest.raises(BrewerError):
        validate_spec({**SPEC, "pump_max_c": 120})


def test_temperature_unit_setting(tmp_path):
    from burpi.app import Brewery
    from burpi.config import load_config

    b = Brewery(load_config(SITE), simulate=True, data_dir=tmp_path)
    try:
        assert b.snapshot()["temp_unit"] == "C"
        b.update_settings({"temp_unit": "F"})
        assert b.snapshot()["temp_unit"] == "F"
        with pytest.raises(CommandError):
            b.update_settings({"temp_unit": "K"})
    finally:
        b.close()


def test_language_setting(tmp_path):
    from burpi.app import LANGUAGES, Brewery
    from burpi.config import load_config

    b = Brewery(load_config(SITE), simulate=True, data_dir=tmp_path)
    try:
        for code in ("de", "pt", "is", "nb"):
            b.update_settings({"language": code})
            assert b.snapshot()["language"] == code
        assert len(LANGUAGES) == 13
        with pytest.raises(CommandError):
            b.update_settings({"language": "xx"})
    finally:
        b.close()
