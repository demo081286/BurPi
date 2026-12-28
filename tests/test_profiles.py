"""Every built-in machine profile must be safe to load and match the wiring in the docs."""

from pathlib import Path

import pytest

from burpi.brewers import BUILTIN_DIR, I2C_PINS, ONEWIRE_PIN, SPI_PINS, profile_to_spec, validate_spec
from burpi.config import load_config
from burpi.hal import build_hardware

PROFILES = sorted(BUILTIN_DIR.glob("*.toml"))
GUIDE = Path(__file__).resolve().parent.parent / "docs" / "hardware-installation.md"
GUIDE_PINS = {"heater": [17, 27], "pump": [22, 23], "contactor": [24]}
# Rated heating power from the manufacturers (sources in the guide).
RATED_W = {"brewzilla-35-gen-3": 2400, "braumeister-plus-50": 3200, "braumeister-plus-50-1-pump": 3200,
           "braumeister-20": 2000, "beer-brew-30": 2500, "beer-brew-60": 3000}


@pytest.mark.parametrize("path", PROFILES, ids=lambda p: p.stem)
def test_profile_loads_and_pins_are_safe(path):
    cfg = load_config(path)
    validate_spec(profile_to_spec(cfg))
    pins = [a["pin"] for a in cfg["actors"]]
    assert len(pins) == len(set(pins))
    assert not set(pins) & (SPI_PINS | I2C_PINS | {ONEWIRE_PIN})
    # A driver or SSR that is off while the pin is low; the Pi's pins are low while it starts.
    assert all(a.get("active_high", True) for a in cfg["actors"])
    hw = build_hardware(cfg, simulate=True)
    assert hw.heaters and all(h.power == 0 for h in hw.heaters.values())
    hw.close()


@pytest.mark.parametrize("stem", RATED_W)
def test_machine_profiles_match_the_installation_guide(stem):
    cfg = load_config(BUILTIN_DIR / f"{stem}.toml")
    for kind, pins in GUIDE_PINS.items():
        used = [a["pin"] for a in cfg["actors"] if a["kind"] == kind]
        assert used == pins[: len(used)]
    watts = sum(a["watts"] for a in cfg["actors"] if a["kind"] == "heater")
    assert watts == RATED_W[stem]
    assert watts / 230 < 16  # one 16 A circuit
    assert f"config/{stem}.toml" in GUIDE.read_text(encoding="utf-8")
