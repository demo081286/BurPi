# Hardware & wiring

> ⚠️ **Read this first.** The power side of a brewery is 230 V at up to 16 A. Mistakes can kill
> or start a fire. Have it built or checked by a qualified electrician (in Norway: an *autorisert
> elektroinstallatør*). Always run the brewery on a circuit with an RCD (jordfeilbryter), and keep
> a hardware over-temperature cut-out wired in series with the elements so the elements switch off
> even if the Pi, the software or an SSR fails.

## Speidel Braumeister PLUS 50 L retrofit

The 50 L Braumeister has two heating elements (about 3.2 kW in total), two circulation pumps and a
PT1000 temperature sensor in the kettle. The retrofit replaces the original control box with:

| Part | Notes |
|---|---|
| Raspberry Pi 4 or 5 | Pi 3B+ works too; the UI is light |
| Touch display | Official 7" (800×480) or any HDMI/DSI touch screen |
| MAX31865 breakout, **PT1000 version** | Reference resistor 4300 Ω (PT100 boards use 430 Ω and won't read a PT1000 correctly) |
| 2 × zero-cross SSR, 25 A, 3–32 V DC input | One per element, **on proper heat sinks**. ~7 A per element |
| Relay module or 2 small SSRs | For the two 27 W pumps |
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
Start from `config/generic-biab.toml`:

- **DS18B20 probes** are cheap and easy (1-wire on GPIO4 with a 4.7 kΩ pull-up). Find the address
  with `ls /sys/bus/w1/devices` and put it in `address`.
- **Several elements** in one kettle are listed together in `heaters = [...]`; they all get the same
  power.
- **Other outputs** (a stirrer, a valve, a light) are actors with `kind = "switch"`. They show up as
  tiles on the Manual screen.

## What the software does for safety

- Heaters are locked off if the sensor gives no valid reading for 3 s, reads outside −20…150 °C,
  or the temperature passes `max_temp_c`.
- If the heaters run at ≥80 % for 10 minutes without at least 1 °C rise (below boiling), they are
  locked: typical of dry firing, a broken element, a sensor out of the liquid or a tripped breaker.
- Locks stay until the brewer presses **Acknowledge** and the cause is gone.
- After a restart, a running brew comes back **paused** with everything off.
- The control loop pings the systemd watchdog. If it hangs, systemd restarts BurPi, and
  `burpi.safeoff` forces every GPIO output off before it starts again.
- Each SSR pulse thread switches its output off when it stops for any reason.
