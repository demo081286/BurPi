# Retrofit guide: replace the controller of an all-in-one brewer

This guide takes a typical electric all-in-one brewer, removes its stock controller and connects
the heating element(s), the pump and a temperature sensor to BurPi. The parts are listed in
[hardware.md](hardware.md#recommended-parts).

> ⚠️ **Mains electricity kills.** You will be working on 230 V at up to 16 A. Have the power side
> built or checked by a qualified electrician (in Norway: an *autorisert elektroinstallatør*).
> Always use an RCD, keep the brewer's own thermal cut-out wired in series with the elements, and
> never work on the machine while it is plugged in.

> 📘 **For a BrewZilla 35 L Gen 3.1.1, a Braumeister 20/50 L or a Beer Brew 30/60**, use the
> [hardware installation guide](hardware-installation.md): parts with ratings, cable sizes, wiring
> with a safety contactor, and tests. Its [notice](hardware-installation.md#read-this-first-certified-electrician-no-liability)
> applies here too: a certified electrician must do the installation, and the project is not liable.

## 1. Find out what your brewer has

Open the controller housing (unplugged!) and note:

| What | Where to look | Why it matters |
|---|---|---|
| Number of heating elements and their wattage | Rating plate, element labels, the controller's relay outputs | One SSR per element. Set `watts` in the profile |
| Pump voltage | Pump label: often 230 V AC, sometimes 12 V DC | 230 V: relay or SSR. 12 V: MOSFET module and the 12 V supply |
| Temperature sensor type | Sensor label, or measure it (below) | Decides the driver |
| Thermal cut-out | A small round switch on or near the element, wired in series | **Keep it.** It's the last line of defence. If its wires go to the controller board instead, it stops working when the board is removed: rewire it as in the [safety chain](hardware-installation.md#safety-chain-24-v-dc) |
| Earth connection | Green/yellow wire to the kettle body | Must stay connected to the plug's earth |

**Identify the temperature sensor** with a multimeter across its two wires at room temperature
(about 20 °C):

| Reading | Sensor | What to do |
|---|---|---|
| ~108 Ω | PT100 | Use a MAX31865 board (PT100 version, 430 Ω reference) |
| ~1080 Ω | PT1000 | Use a MAX31865 board (PT1000 version, 4300 Ω reference) |
| ~12.5 kΩ, ~62 kΩ or ~125 kΩ (often 10/50/100 kΩ types) | NTC thermistor | Keep it and read it with an ADS1115 board, see [sensors.md](sensors.md#ntc-thermistor-wiring-ads1115) |
| Three wires to a small chip | DS18B20 | Connect it directly to the Pi |

[sensors.md](sensors.md#sensors-in-common-brewers) lists what is known about the sensors in
common brewers. If in doubt, a stainless DS18B20 probe in a thermowell is the simplest choice and works in any
kettle.

## 2. Remove the stock controller

1. Unplug the brewer and take photos of all wiring before you disconnect anything.
2. Label the wires: element(s), pump, sensor, thermal cut-out, mains in, earth.
3. Disconnect the controller board. Leave the thermal cut-out, the earth wire and the mains
   cable's strain relief in place.

## 3. Build the BurPi box

Use a plastic enclosure with DIN rail, or a metal one that is earthed. Keep the 230 V side and the
low-voltage side (Pi, sensor) apart.

```
mains L ──► RCD ──► fuse ──┬──► SSR 1 (load side) ──► thermal cut-out ──► main element ──► N
                           ├──► SSR 2 (load side) ──► thermal cut-out ──► boost element ─► N
                           ├──► relay (NO)        ─────────────────────► pump (230 V) ──► N
                           └──► 5 V supply for the Pi
mains PE ────────────────────────────────────────────────────────────► kettle body (earth)

Pi GPIO17 ──► SSR 1 input +      Pi GND ──► SSR 1/2 input −
Pi GPIO27 ──► SSR 2 input +
Pi GPIO22 ──► relay IN
Pi GPIO4  ──► DS18B20 data (4.7 kΩ pull-up to 3.3 V)
```

The pin numbers match [`config/generic-all-in-one.toml`](../config/generic-all-in-one.toml).
If your machine has one element, leave out SSR 2 and start from
[`config/generic-biab.toml`](../config/generic-biab.toml).

- An SSR usually fails switched on. A contactor that the thermal cut-out can open is strongly
  recommended: see [the BurPi control box](hardware-installation.md#the-burpi-control-box).
- Mount each SSR on a heat sink sized for the element. A 2.5 kW element at 230 V draws about 11 A,
  and an SSR loses roughly 1–1.5 W per amp as heat.
- Prefer relay boards that are **active high**, or SSRs. Many cheap relay boards switch on when
  the pin goes low (set `active_high = false` for those), and the Pi's pins can sit low while it
  boots, which switches such a relay on until BurPi starts.
- For a 12 V pump, use a logic-level MOSFET module on the 12 V side instead of a relay.

## 4. Install BurPi and test without water

1. Install Raspberry Pi OS and BurPi as in [install.md](install.md), with the profile that fits:
   `sudo ./deploy/install.sh config/generic-all-in-one.toml`
2. Edit `/etc/burpi/config.toml`: the sensor address (`ls /sys/bus/w1/devices`), `watts` for each
   element, and the pins if you used others. Then `sudo systemctl restart burpi`.
3. **With the elements disconnected**, open the Manual screen and check that the pump tile runs the
   pump and that the temperature looks right.
4. Reconnect the elements, fill the kettle with water, and run the "Quick test (water)" recipe.
   Compare the temperature with a trusted thermometer and set `offset_c` if needed.

## 5. Share your machine

When your retrofit works, please open an issue or a pull request with the brewer's name, photos
of the stock wiring, and your profile. That way the next owner of the same machine can follow
your steps.
