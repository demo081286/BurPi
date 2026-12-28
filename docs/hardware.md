# Hardware & wiring

> ⚠️ **Read this first.** The power side of a brewery is 230 V at up to 16 A. Mistakes can kill
> or start a fire. Have it built or checked by a qualified electrician (in Norway: an *autorisert
> elektroinstallatør*). Always run the brewery on a circuit with an RCD (residual current device), and keep
> a hardware over-temperature cut-out wired in series with the elements so the elements switch off
> even if the Pi, the software or an SSR fails.

> 📘 **For a BrewZilla 35 L Gen 3.1.1, a Braumeister 20/50 L or a Beer Brew 30/60**, use the
> [hardware installation guide](hardware-installation.md): parts with ratings, cable sizes, wiring
> with a safety contactor, and tests. Its [notice](hardware-installation.md#read-this-first-certified-electrician-no-liability)
> applies here too: a certified electrician must do the installation, and the project is not liable.

## Recommended parts

This is the kit for a typical all-in-one brewer with one or two elements and one pump. The
[retrofit guide](retrofit.md) shows how it goes together. Links to tested parts will be added
here as people build and report back; until then the right-hand column says what to look for.

| Part | Qty | What to look for | Tested link |
|---|---|---|---|
| Raspberry Pi 4 (2 GB+) or Pi 5 | 1 | Pi 3B+ also works; the UI is light | – |
| Official Pi power supply | 1 | 5 V 3 A (Pi 4) or 5 V 5 A (Pi 5). Separate from the 230 V switching | – |
| microSD card | 1 | 16 GB+, A1/A2 rated | – |
| Touch display | 1 | Official 7" DSI display (800×480 or Touch Display 2), or any HDMI touch screen | – |
| Solid-state relay (SSR) | 1 per element | Zero-cross, 3–32 V DC input, 24–380 V AC output, rated at least 2× the element current (25 A for ≤ 2.5 kW, 40 A above). Buy from a known brand or distributor: unbranded SSRs are often fake and under-rated | – |
| Heat sink for each SSR | 1 per SSR | Sized for the SSR, with thermal paste | – |
| Pump switch | 1 | 230 V pump: small SSR or active-high relay module. 12 V pump: logic-level MOSFET module | – |
| Temperature probe | 1 | Stainless waterproof DS18B20 (simplest), PT100/PT1000 with a MAX31865 board, or keep the brewer's NTC probe with an ADS1115 board. See [sensors.md](sensors.md) | – |
| Thermowell | 1 | Stainless, fits the probe and a free fitting in the kettle (often 1/2" BSP) | – |
| 4.7 kΩ resistor | 1 | Pull-up for the DS18B20 data line | – |
| ADS1115 board + 1 % resistor | 1 | Only for an NTC probe: 16-bit I2C ADC, plus a series resistor of the thermistor's value | – |
| Enclosure | 1 | DIN-rail box with room for the SSRs and heat sinks, cable glands for every cable | – |
| RCD (residual current device), 30 mA | 1 | In the house installation or in the box | – |
| Fuse or MCB | 1 | Sized for the brewer's total current | – |

Keep the brewer's own thermal cut-out wired in series with the elements. On some machines it goes to the
controller board instead and stops working when the board is removed: see the
[safety chain](hardware-installation.md#safety-chain-24-v-dc). If the brewer has none, fit one
(a bimetal cut-out around 120–130 °C on the element housing) before using the brewer with BurPi.

## Speidel Braumeister PLUS 50 L retrofit

The 50 L Braumeister has two heating elements (about 3.2 kW in total), two circulation pumps and a
PT1000 temperature sensor in the kettle. The retrofit replaces the original control box with:

| Part | Notes |
|---|---|
| Raspberry Pi 4 or 5 | Pi 3B+ works too; the UI is light |
| Touch display | Official 7" (800×480) or any HDMI/DSI touch screen |
| MAX31865 breakout, **PT1000 version** | Reference resistor 4300 Ω (PT100 boards use 430 Ω and won't read a PT1000 correctly) |
| 2 × zero-cross SSR, 25 A, 3–32 V DC input | One per element, **on proper heat sinks**. ~7 A per element |
| Relay module or 2 small SSRs | For the two pumps (9 W each in the 2017 manual) |
| Separate 5 V supply for the Pi | Don't power the Pi from the SSR side |
| Over-temperature cut-out | Keep the Braumeister's original one in series with the elements if fitted |

Check the rating plate on your machine and set `watts` in the profile accordingly. The values are
used for the display and the simulator; control works on percentages either way.

### Wiring the Pi (BCM pin numbers, matching `config/braumeister-plus-50.toml`)

| Function | Pi pin | Goes to |
|---|---|---|
| Element 1 | GPIO17 (pin 11) | SSR 1 input + (input − to GND) |
| Element 2 | GPIO27 (pin 13) | SSR 2 input + |
| Pump 1 | GPIO22 (pin 15) | Relay/SSR input |
| Pump 2 | GPIO23 (pin 16) | Relay/SSR input |
| Main contactor K1 | GPIO24 (pin 18) | Driver chip, never directly: see [the control box](hardware-installation.md#pi-connections) |
| MAX31865 VIN | 3.3 V (pin 1) | |
| MAX31865 GND | GND (pin 6) | |
| MAX31865 CLK | GPIO11 / SCLK (pin 23) | |
| MAX31865 SDO | GPIO9 / MISO (pin 21) | |
| MAX31865 SDI | GPIO10 / MOSI (pin 19) | |
| MAX31865 CS | GPIO8 / CE0 (pin 24) | |

The Pi's 3.3 V GPIO drives most DC-input SSRs directly. Many cheap relay boards are **active low**
(the relay switches on when the pin goes low): set `active_high = false` for those actors.

### The PT1000 sensor

A PT1000 reads about 1.08–1.1 kΩ at room temperature; measure it with a multimeter to confirm.
The Braumeister sensor has two wires, so use `wires = 2` and set your MAX31865 board's jumpers
for 2-wire operation (see the board's documentation). Two-wire RTDs read slightly high because of
the cable resistance; compare with a trusted thermometer in water and set `offset_c`.

## Other machines

Anything with a temperature sensor, heating elements and optional pumps can be driven by BurPi.
[sensors.md](sensors.md) lists the sensors used in common brewers (Braumeister, Brewtools,
BrewZilla, Klarstein and others) and how to connect each kind.
For budget all-in-one brewers, follow the [retrofit guide](retrofit.md) and start from
`config/generic-all-in-one.toml` or `config/generic-biab.toml`:

- **DS18B20 probes** are cheap and easy (1-wire on GPIO4 with a 4.7 kΩ pull-up). Find the address
  with `ls /sys/bus/w1/devices` and put it in `address`.
- **NTC thermistors** (the stock probe of many budget brewers) are read through an ADS1115 board
  on I2C (GPIO2/3). See [sensors.md](sensors.md#ntc-thermistor-wiring-ads1115).
- **Several elements** in one kettle are listed together in `heaters = [...]`; they all get the same
  power.
- **Other outputs** (a stirrer, a valve, a light) are actors with `kind = "switch"`. They show up as
  tiles on the Manual screen.

## What the software does for safety

- Heaters are locked off if the sensor gives no valid reading for 3 s, reads outside −20…150 °C,
  or the temperature passes `max_temp_c`.
- If the heaters run at ≥80 % for 10 minutes without at least 1 °C rise (below boiling), they are
  locked: typical of dry firing, a broken element, a sensor out of the liquid or a tripped breaker.
- With an actor of `kind = "contactor"`, the main contactor is closed only while BurPi heats, holds a
  temperature or runs a pump. It opens on every lock. Wire it
  [after the safety chain](hardware-installation.md#safety-chain-24-v-dc), never instead of it.
- Locks stay until the brewer presses **Acknowledge** and the cause is gone.
- After a restart, a running brew comes back **paused** with everything off.
- The control loop pings the systemd watchdog. If it hangs, systemd restarts BurPi, and
  `burpi.safeoff` forces every GPIO output off before it starts again.
- Each SSR pulse thread switches its output off when it stops for any reason.
