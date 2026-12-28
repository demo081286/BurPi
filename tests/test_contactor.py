"""The main contactor is closed only while BurPi heats or pumps, and opens on every fault."""

import copy
import tomllib
from pathlib import Path

import pytest

from burpi.app import Brewery, CommandError
from burpi.brewers import BrewerError, profile_to_spec, spec_to_profile, validate_spec
from burpi.config import _validate, load_config
from burpi.safeoff import actors_to_turn_off

PROFILE = Path(__file__).resolve().parent.parent / "config" / "braumeister-plus-50.toml"


@pytest.fixture
def b(tmp_path):
    b = Brewery(load_config(PROFILE), simulate=True, data_dir=tmp_path)
    yield b
    b.close()


def run(b, seconds, dt=0.5):
    for _ in range(int(seconds / dt)):
        b.tick(dt)


def heating(b):
    return any(h.power > 0 for h in b.hw.heaters.values())


def test_open_until_heating_starts_and_closes_before_the_elements(b):
    k1 = b.hw.contactor
    run(b, 10)
    assert not k1.is_on
    b.kettle_command("main", mode="power", power=100)
    b.tick(0.5)
    assert k1.is_on and not heating(b)
    b.tick(0.5)
    assert k1.is_on and heating(b)


def test_opens_after_the_elements_when_heating_stops(b):
    b.kettle_command("main", mode="power", power=100)
    run(b, 5)
    b.kettle_command("main", mode="off")
    b.tick(0.5)
    assert b.hw.contactor.is_on and not heating(b)
    run(b, 4)
    assert not b.hw.contactor.is_on


def test_stays_closed_while_holding_a_temperature(b):
    b.hw.world.kettles["main"].water_c = b.hw.world.kettles["main"].sensor_c = 70
    b.kettle_command("main", mode="auto", target=60)
    run(b, 60)
    assert not heating(b) and b.hw.contactor.is_on


def test_pumps_need_it_too_also_when_switched_by_hand(b):
    run(b, 1)
    b.set_switch(b.main_kettle.pumps[0].id, True)
    run(b, 10)
    assert b.hw.contactor.is_on
    b.set_switch(b.main_kettle.pumps[0].id, False)
    run(b, 5)
    assert not b.hw.contactor.is_on


def test_zero_power_does_not_close_it(b):
    b.kettle_command("main", mode="power", power=0)
    run(b, 5)
    assert not b.hw.contactor.is_on


def test_fault_opens_it_even_with_the_pumps_on(b):
    b.kettle_command("main", mode="auto", target=60, pumps=True)
    run(b, 5)
    b.hw.world.kettles["main"].sensor_disconnected = True
    run(b, 10)
    assert b.main_kettle.locked and not b.hw.contactor.is_on
    b.hw.world.kettles["main"].sensor_disconnected = False
    run(b, 5)
    assert not b.hw.contactor.is_on  # until the fault is acknowledged
    b.acknowledge_faults()
    run(b, 5)
    assert b.hw.contactor.is_on


def test_emergency_stop_opens_it_at_once(b):
    b.kettle_command("main", mode="power", power=100, pumps=True)
    run(b, 5)
    b.emergency_stop()
    assert not b.hw.contactor.is_on
    run(b, 5)
    assert not b.hw.contactor.is_on


def test_cannot_be_switched_by_hand(b):
    assert "contactor" not in [s["id"] for s in b.snapshot()["switches"]]
    assert b.snapshot()["contactor"]["on"] is False
    with pytest.raises(CommandError):
        b.set_switch("contactor", True)


def test_brewer_without_contactor_heats_at_once(tmp_path):
    cfg = load_config(PROFILE)
    cfg["actors"] = [a for a in cfg["actors"] if a["kind"] != "contactor"]
    b = Brewery(cfg, simulate=True, data_dir=tmp_path)
    b.kettle_command("main", mode="power", power=100)
    b.tick(0.5)
    assert heating(b) and b.snapshot()["contactor"] is None
    b.close()


def test_control_loop_error_opens_it(b, monkeypatch):
    b.kettle_command("main", mode="power", power=100)
    run(b, 5)

    def broken(dt):
        b._stop.set()
        raise RuntimeError("test")

    monkeypatch.setattr(b, "tick", broken)
    b._loop()
    assert not b.hw.contactor.is_on and not heating(b)


def test_copied_brewer_keeps_the_contactor():
    spec = validate_spec(profile_to_spec(load_config(PROFILE)))
    assert spec["contactor_pin"] == 24
    cfg = spec_to_profile(spec)
    _validate(cfg)
    assert [a["pin"] for a in cfg["actors"] if a["kind"] == "contactor"] == [24]
    assert validate_spec({**spec, "contactor_pin": ""})["contactor_pin"] is None
    with pytest.raises(BrewerError):
        validate_spec({**spec, "contactor_pin": spec["heaters"][0]["pin"]})


def test_config_rejects_misuse():
    cfg = tomllib.loads(PROFILE.read_text(encoding="utf-8"))
    as_pump = copy.deepcopy(cfg)
    as_pump["kettles"][0]["pumps"].append("contactor")
    with pytest.raises(ValueError, match="can't be a pump"):
        _validate(as_pump)
    cfg["actors"].append({"id": "k2", "kind": "contactor", "driver": "gpio", "pin": 25})
    with pytest.raises(ValueError, match="only one"):
        _validate(cfg)


def test_safeoff_turns_it_off():
    assert 24 in [a["pin"] for a in actors_to_turn_off(str(PROFILE), None)]
