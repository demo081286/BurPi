"""NTC thermistor support (ADS1115 on I2C), tested against a fake ADC."""

import math
import time

import pytest

from burpi.brewers import BrewerError, profile_to_spec, spec_to_profile, validate_spec
from burpi.hal import SENSOR_DRIVERS
from burpi.hal.sensors import ADS1115NTC, ntc_resistance, ntc_to_c


def ntc_r(temp_c, r25=10000.0, beta=3950.0):
    return r25 * math.exp(beta * (1 / (temp_c + 273.15) - 1 / 298.15))


class FakeADS1115:
    """Answers like an ADS1115 whose input `channel` sits in a divider with the given NTC."""

    def __init__(self, resistance_by_channel, series=10000.0, supply=3.3):
        self.r = resistance_by_channel
        self.series = series
        self.supply = supply
        self.pointer = 0
        self.config = 0
        self.closed = False

    def write(self, data):
        self.pointer = data[0]
        if len(data) == 3:
            self.config = (data[1] << 8) | data[2]

    def read(self, n):
        if self.pointer == 0x01:
            return bytes([0x80 | (self.config >> 8) & 0x7F, self.config & 0xFF])  # conversion done
        channel = ((self.config >> 12) & 0b111) - 0b100
        r = self.r[channel]
        volts = self.supply if r is None else self.supply * r / (self.series + r)
        raw = max(0, min(32767, round(volts / 4.096 * 32768)))
        return bytes([raw >> 8, raw & 0xFF])

    def close(self):
        self.closed = True


def wait_value(sensor, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if (v := sensor.read()) is not None:
            return v
        time.sleep(0.01)
    return None


def test_ntc_math():
    assert ntc_to_c(10000, 10000, 3950) == pytest.approx(25.0, abs=1e-6)
    for temp in (10, 65, 78, 100):
        assert ntc_to_c(ntc_r(temp), 10000, 3950) == pytest.approx(temp, abs=1e-6)
        assert ntc_to_c(ntc_r(temp, 50000), 50000, 3950) == pytest.approx(temp, abs=1e-6)
    # Steinhart-Hart for a common 10k probe gives ~25 C at 10 kOhm.
    assert ntc_to_c(10000, 0, 0, (1.009249522e-3, 2.378405444e-4, 2.019202697e-7)) == pytest.approx(25, abs=0.5)
    assert ntc_resistance(1.65, 3.3, 10000) == pytest.approx(10000)
    assert ntc_resistance(3.3, 3.3, 10000) is None   # open probe
    assert ntc_resistance(0.0, 3.3, 10000) is None   # shorted probe


def test_ads1115_ntc_reads_the_right_channel():
    fake = FakeADS1115({0: ntc_r(20), 2: ntc_r(66.5)})
    sensor = ADS1115NTC("t", "Kettle", channel=2, device=fake, interval_s=0.01)
    try:
        assert wait_value(sensor) == pytest.approx(66.5, abs=0.1)
    finally:
        sensor.close()
    assert fake.closed


def test_ads1115_ntc_open_probe_gives_no_reading():
    fake = FakeADS1115({0: None})
    sensor = ADS1115NTC("t", "Kettle", channel=0, device=fake, interval_s=0.01)
    try:
        assert wait_value(sensor, timeout=0.3) is None  # the safety layer turns this into a fault
    finally:
        sensor.close()


def test_ntc_driver_is_registered():
    assert "ntc" in SENSOR_DRIVERS


SPEC = {
    "name": "Klarstein 30 L",
    "sensor": {"driver": "ntc", "r25": 50000, "beta": 3950, "series_resistor": 47000, "channel": 1},
    "heaters": [{"name": "Element", "pin": 17, "watts": 2500}],
}


def test_custom_brewer_with_ntc():
    clean = validate_spec(SPEC)
    assert clean["sensor"] == {"driver": "ntc", "r25": 50000, "beta": 3950, "series_resistor": 47000,
                               "channel": 1, "i2c_address": 0x48, "offset_c": 0}
    profile = spec_to_profile(clean)
    assert profile["sensors"][0]["i2c_bus"] == 1
    assert profile_to_spec(profile)["sensor"] == clean["sensor"]
    for bad in (
        {**SPEC, "heaters": [{"pin": 2, "watts": 2000}]},                       # I2C SDA
        {**SPEC, "heaters": [{"pin": 3, "watts": 2000}]},                       # I2C SCL
        {**SPEC, "sensor": {**SPEC["sensor"], "channel": 4}},
        {**SPEC, "sensor": {**SPEC["sensor"], "i2c_address": 0x50}},
        {**SPEC, "sensor": {**SPEC["sensor"], "beta": 100}},
    ):
        with pytest.raises(BrewerError):
            validate_spec(bad)


def test_ntc_profile_with_steinhart_is_not_copied_into_the_form():
    profile = spec_to_profile(validate_spec(SPEC))
    profile["sensors"][0]["steinhart"] = [1e-3, 2e-4, 1e-7]
    assert profile_to_spec(profile) is None
