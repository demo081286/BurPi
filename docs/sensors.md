# Temperature sensors

BurPi reads three kinds of temperature sensor. Between them they cover the stock probe of most
electric brewers, so a retrofit can often keep the probe that is already in the kettle.

| Driver | Sensor | Interface | Typical use |
|---|---|---|---|
| `ds18b20` | DS18B20 digital probe | 1-wire on GPIO4, 4.7 kΩ pull-up to 3.3 V | Brewtools, home-built kettles, any kettle with a thermowell |
| `max31865` | PT100 or PT1000 RTD (2, 3 or 4 wires) | MAX31865 board on SPI0 | Braumeister, Brewtools PT1000 sensors, professional probes |
| `ntc` | NTC thermistor (10 kΩ, 50 kΩ, 100 kΩ …) | Voltage divider read by an ADS1115 ADC on I2C | The stock probe of many budget all-in-one brewers |

## Sensors in common brewers

Manufacturers rarely publish what sensor they use, so this table is filled in from spare-part
listings and retrofit reports. **Always check your own machine** with a multimeter (see
[Identify a sensor](#identify-a-sensor)): models change between generations, and the same
machine can be sold under several brands. Please send a pull request when you have confirmed a
machine.

| Brewer | Sensor | BurPi driver | How sure | Source |
|---|---|---|---|---|
| Speidel Braumeister 10/20/50 L | PT1000, 2-wire | `max31865`, PT1000 board | Confirmed | [CraftBeerPi 4 Braumeister example](https://openbrewing.gitbook.io/craftbeerpi4_support/readme/examples/example-braumeister), [`braumeister-plus-50.toml`](../config/braumeister-plus-50.toml) |
| Brewtools (B40, B80, B150 and accessories), older sensors | DS18B20 | `ds18b20` | Confirmed for the listed spare parts | [Brewtools DS18B20 sensors](https://www.brewtools.com/products/accessories/sensors/temp-sensor-mash-500mm-kit-ds18b20-temperature-sensor-7712790-p0000000493), [MoreWine tank sensor](https://morewine.com/products/brewtools-replacement-temp-sensor-tank-90mm-m20x15-v2023) |
| Brewtools, newer sensors with an LP12 3-pin connector | PT1000 | `max31865`, PT1000 board | Sensor type confirmed; whether it is 2- or 3-wire is not verified, measure the pins | [Brewtools PT1000 sensor](https://www.brewtools.us/sensors/7713462/temp-sensor-pt1000-tc15-90mm-lp12-3-pin-connector) |
| KegLand BrewZilla / RoboBrew / DigiBoil | NTC thermistor | `ntc` | Type confirmed; resistance and B value **not published**, measure it | [KegLand thermistor probe](https://kegland.com.au/products/brewzilla-gen3-replacement-thermistor-temperature-probe), [Williams Brewing](https://www.williamsbrewing.com/Home-Brewing-Equipment/Wort-Making-Equipment/All-In-One-Wort-Making-Machines/Brewzilla/Robobrew-Thermistor-Probe) |
| Klarstein (Maischfest, Mundschenk, Brauheld …) | NTC thermistor | `ntc` | Type confirmed by one retrofit; resistance not published | [Retrofit write-up](https://tinkerjournal.net/posts/klarstein/) |
| Grainfather G30 / G40 / G70 | Unknown | – | Not verified | Grainfather doesn't publish it. Please measure and report |
| Brewster Beacon 40 / 70 | Unknown | – | Not verified | The [product page](https://www.geterbrewed.com/brewster-beacon-40-litre-all-in-one-brewing-system/) doesn't name the sensor |
| Brew Monk (Magnus, Titan, B40/B50) | Unknown | – | Not verified | No spare-part listing found |
| Other budget all-in-one brewers (Hendi, Bielmeier and unbranded) | Usually an NTC thermistor | `ntc` | Not verified per model | Measure it |

If a sensor is unknown or the stock probe is damaged, a stainless DS18B20 probe in a thermowell
works in any kettle.

## Identify a sensor

Unplug the brewer, disconnect the sensor from the stock controller and measure across its wires
at room temperature (about 20 °C):

| Reading | Sensor | What to use |
|---|---|---|
| ~108 Ω | PT100 | `max31865`, PT100 board (430 Ω reference) |
| ~1080 Ω | PT1000 | `max31865`, PT1000 board (4300 Ω reference) |
| ~12.5 kΩ | 10 kΩ NTC | `ntc` with `r25 = 10000` |
| ~62 kΩ | 50 kΩ NTC | `ntc` with `r25 = 50000` |
| ~125 kΩ | 100 kΩ NTC | `ntc` with `r25 = 100000` |
| Three wires to a small chip, no sensible resistance | DS18B20 | `ds18b20` |

Three wires with two of them nearly shorted (a few ohms between them) is a 3-wire RTD: use
`wires = 3`.

The NTC values above assume B = 3950, the most common value. To find the B value of your probe,
also measure it in hot water next to a trusted thermometer (around 60–70 °C) and compute:

```
B = ln(R_cold / R_hot) / (1 / T_cold - 1 / T_hot)      temperatures in kelvin (°C + 273.15)
```

## NTC thermistor wiring (ADS1115)

The Pi has no analog inputs, so an ADS1115 board (16-bit ADC, I2C) reads the thermistor. Power
the ADS1115 and the divider from the Pi's **3.3 V** pin, never 5 V: the ADC input must not go above
its supply.

```
Pi 3.3 V (pin 1) ──┬──► ADS1115 VDD
                   └──► series resistor ──┬──► ADS1115 A0
                                          └──► thermistor ──► GND
Pi GND   (pin 6)  ────► ADS1115 GND
Pi GPIO2 / SDA (pin 3) ► ADS1115 SDA
Pi GPIO3 / SCL (pin 5) ► ADS1115 SCL
ADS1115 ADDR ─────────► GND   (address 0x48)
```

Use a 1 % series resistor of about the same value as the thermistor (10 kΩ for a 10 kΩ NTC,
47 kΩ for a 50 kΩ NTC, 100 kΩ for a 100 kΩ NTC). The install script enables I2C; check that the
board answers with `i2cdetect -y 1` (package `i2c-tools`).

```toml
[[sensors]]
id = "kettle_temp"
name = "Kettle"
driver = "ntc"
r25 = 10000              # thermistor resistance at 25 °C
beta = 3950              # B value (B25/85 or B25/50 from the datasheet)
series_resistor = 10000  # the fixed resistor in the divider
channel = 0              # ADS1115 input A0-A3
i2c_address = 0x48       # 0x48-0x4B depending on the ADDR pin
i2c_bus = 1
supply_v = 3.3           # the voltage on the divider
# steinhart = [1.009249522e-3, 2.378405444e-4, 2.019202697e-7]  # optional, replaces r25/beta
offset_c = 0.0           # calibrate against a trusted thermometer
```

An open or shorted probe reads as "no valid temperature", and the safety layer locks the heaters
just like it does for the other sensors. One ADS1115 can read four probes on A0–A3.

NTC probes are less accurate than an RTD, typically ±0.5–1 °C at mash temperatures with an
unknown B value. Calibrate `offset_c` at mash temperature, and set `beta` from a two-point
measurement if the reading drifts towards the boil.

If you installed BurPi before NTC support, run `sudo ./deploy/install.sh` again (or
`sudo raspi-config nonint do_i2c 0 && sudo usermod -a -G i2c burpi`, then reboot) so that BurPi can
open the I2C bus.
