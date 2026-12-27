<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/logo-on-dark.png">
  <img src="docs/img/logo-on-light.png" alt="BurPi" width="300">
</picture>

# BurPi 🍺

**Give your electric all-in-one brewer a better brain.**

Most budget all-in-one brewers (the many 30–70 L "brew in a basket" machines sold under dozens of
brand names) are good kettles with a basic controller. BurPi replaces that controller. Unplug the
stock control board, wire the **heating element**, the **pump** and a **temperature sensor** to a
Raspberry Pi through a couple of solid-state relays, and brew from a touch screen on the machine
or from any phone, tablet or PC on your home network.

*BurPi = burp + Raspberry Pi.*

![Brew day on a 1280×800 touch screen](docs/img/brew-day.png)

## How it works

```
  Stock brewer                    BurPi box                       You
  ─────────────                   ─────────                       ───
  heating element(s) ◄── 230 V ── SSR   ◄─┐
  pump               ◄── 230 V ── relay ◄─┼─ Raspberry Pi ◄─────► touch screen
  temperature sensor ─────────────────────┘   + BurPi    ◄─────► phone / tablet / PC
  thermal cut-out (stays in series with the elements)
```

1. **Pick parts** from the [recommended hardware list](docs/hardware.md#recommended-parts):
   a Raspberry Pi, a touch screen, SSRs, a relay and a temperature probe.
2. **Rewire the brewer** with the [retrofit guide](docs/retrofit.md): the stock controller comes out,
   the element, pump and sensor go to the BurPi box, the machine's own thermal cut-out stays.
3. **Install BurPi** on the Pi with one command, choose the machine profile closest to yours, and
   brew. Updates come from the Settings screen.

## Supported machines

| Machine | Profile | Notes |
|---|---|---|
| Generic all-in-one, 1 element + pump | [`generic-biab.toml`](config/generic-biab.toml) | The simplest retrofit: one SSR, one relay, one DS18B20 |
| Generic all-in-one, main + boost element + pump | [`generic-all-in-one.toml`](config/generic-all-in-one.toml) | Many budget brewers split the power over two elements |
| Speidel Braumeister 50 L, two pumps | [`braumeister-plus-50.toml`](config/braumeister-plus-50.toml) | 2 elements, 2 pumps, PT1000 |
| Speidel Braumeister PLUS 50 L, one pump | [`braumeister-plus-50-1-pump.toml`](config/braumeister-plus-50-1-pump.toml) | 3.2 kW, 1 pump. Not tested on a machine yet |
| Speidel Braumeister 20 L | [`braumeister-20.toml`](config/braumeister-20.toml) | 2 kW, 1 pump, PT1000. Not tested on a machine yet |
| KegLand BrewZilla 35 L Gen 3.1.1 | [`brewzilla-35-gen-3.toml`](config/brewzilla-35-gen-3.toml) | 1900 + 500 W, 1 pump. Not tested on a machine yet |
| Beer Brew 30 / 60 | [`beer-brew-30.toml`](config/beer-brew-30.toml), [`beer-brew-60.toml`](config/beer-brew-60.toml) | 2.5 / 3 kW, 1 pump. Not tested on a machine yet |

The [hardware installation guide](docs/hardware-installation.md) covers the named machines: parts,
cable sizes, wiring and tests for a 230 V, 16 A supply.

The [sensor guide](docs/sensors.md#sensors-in-common-brewers) lists the temperature sensors used in
Braumeister, Brewtools, BrewZilla, Klarstein and other brewers, and how BurPi reads each kind.

Have a different machine? Copy the closest profile, or open an issue with photos of the stock
controller's wiring and the rating plate, and we'll add it.

## Why another one?

CraftBeerPi showed that people want this. BurPi aims to make it feel like a finished appliance:

- **Built around the brew day, not the hardware.** The main screen tells you which step you're on, what's happening and what you need to do next. Sensors and relays live in a config file.
- **Touch-first.** Large targets, works with wet fingers, dark theme for a dim brewery, readable from across the room. Scales from the 800×480 official 7" display to a phone.
- **Safety by default.** Sensor loss, over-temperature and "heating hard but nothing happens" (dry fire, broken element, tripped breaker) lock the heaters until you acknowledge. Restarts never resume heating on their own. A systemd watchdog plus a post-stop script force every output off if the process dies.
- **A simulator built in.** Run a whole brew day at 60× speed on your laptop, inject faults, tune PID values, and develop the UI without a Pi or a drop of water.
- **Zero dependencies.** Python standard library only (plus `gpiozero`/`spidev`, which ship with Raspberry Pi OS). No build step for the UI. Easy to hack on.

## Status

`v0.2` — single-vessel breweries: one kettle, any number of heating elements and pumps. Updates from the UI (stable and beta channels).

| | |
|---|---|
| ✅ | Step programs: heat, rest, action prompts, boil with hop alerts, cooling |
| ✅ | PID with ramp band (full power until close, then gentle hold, ~0.3 °C overshoot in simulation) |
| ✅ | PID autotune per brewer (relay test, Tyreus-Luyben PI values saved automatically) |
| ✅ | Time-proportional SSR control, multiple elements per kettle |
| ✅ | Pump pauses during rests (like the original Braumeister controller) |
| ✅ | [Brewfather](docs/brewfather.md) ([BurPi Pro](docs/pro.md)): recipes, batches, measurements, batch status, inventory and live temperature |
| ✅ | BeerXML import (BeerSmith, Brewer's Friend, …) and an on-screen recipe editor |
| ✅ | Live UI over Server-Sent Events in 13 languages (English, Norwegian, Swedish, Danish, Finnish, Icelandic, German, French, Spanish, Portuguese, Polish, Czech, Slovak) |
| ✅ | Session recovery after restart |
| ✅ | [Brew log](docs/brew-log.md): every brew recorded (temperatures, steps, alerts, faults, measurements), the last 30 kept on the Pi, download to phone/PC or copy to a USB stick |
| ✅ | Kettle temperature and network status in the top bar, WiFi setup and Ethernet/WiFi priority on the touch screen |
| ✅ | API limited to the local network, one-tap updates from GitHub Releases with automatic rollback |
| ✅ | Drivers: MAX31865 (PT100/PT1000), DS18B20, NTC thermistors (ADS1115), GPIO relays/SSRs, simulator |
| ✅ | [Android app](docs/android.md): finds BurPi on the network, same screens as the touch display, brew alerts as notifications |
| 🧪 | [Sailfish OS app](docs/sailfish.md): the same for Sailfish phones, first test version |
| 🔜 | Fermentation control, multi-vessel (HERMS/RIMS) |

## Try it in 30 seconds (no hardware)

```bash
git clone https://github.com/demo081286/BurPi && cd BurPi
python3 -m burpi --sim --speed 30
```

Open <http://localhost:8080>. `--speed 30` runs the simulated brewery 30× faster than real time.
Requires Python 3.11+.

## Install on a Raspberry Pi

```bash
sudo ./deploy/install.sh config/generic-all-in-one.toml
```

Then see [docs/install.md](docs/install.md) for kiosk mode (full-screen Chromium on the touch display)
and [docs/retrofit.md](docs/retrofit.md) for wiring.

**Docker** instead? There is an image for the Pi and for PCs, see [docs/docker.md](docs/docker.md). To
look at the simulator: `docker run --rm -p 127.0.0.1:8080:8080 ghcr.io/demo081286/burpi:beta --sim --speed 30`

## Android app

**[Add BurPi to Obtainium](docs/android.md#obtainium-recommended)** to get the app and its updates
straight from GitHub, or download `BurPi-vX.Y.Z.apk` from the
[releases](https://github.com/demo081286/BurPi/releases). See [docs/android.md](docs/android.md).

## Sailfish OS app

Download the `harbour-burpi` package for your phone from the
[releases](https://github.com/demo081286/BurPi/releases) and see [docs/sailfish.md](docs/sailfish.md).

> ⚠️ **Mains electricity kills.** An all-in-one brewer draws 2–3 kW at 230 V. Have the power side
> built or checked by a qualified electrician, always use an RCD (residual current device), and keep a
> hardware thermal cut-out in series with the elements. BurPi's software checks are a second
> line of defence, not the first.
>
> **The installation must be done by a certified electrician.** BurPi is provided without warranty,
> and the project is not liable for injury, damage or loss: see the
> [full notice](docs/hardware-installation.md#read-this-first-certified-electrician-no-liability).

## Machine profiles

Everything about your hardware lives in one TOML file in `config/`:

- [`generic-biab.toml`](config/generic-biab.toml) — one element, one pump, one DS18B20
- [`generic-all-in-one.toml`](config/generic-all-in-one.toml) — main + boost element, one pump, one DS18B20
- [`braumeister-plus-50.toml`](config/braumeister-plus-50.toml) — Speidel Braumeister 50 L (2 elements, 2 pumps, PT1000)
- the machines in the [table above](#supported-machines)

A profile lists `sensors`, `actors` (heaters, pumps, other switches) and `kettles` that tie them
together, plus PID values and safety limits. `pump_max_c` on a kettle stops its pumps at and above
that temperature (82 °C in the Braumeister profile) so they don't run at the boil. Copy the closest one and edit it.

You can also switch profiles without touching a file: **Settings › Brewer** lists the profile from
`/etc/burpi/config.toml`, every built-in profile and your own brewers, with a Hardware/Simulator
switch. **Add custom brewer** makes a single-kettle profile (sensor, elements and pumps with their
GPIO pins, limits and PID values) that is saved in the data folder (`/var/lib/burpi/brewers/`).
You can only switch while no brew is running and the kettle is off. `[security]`, `[update]`, host
and port always come from `/etc/burpi/config.toml`.

## Adding hardware support

A driver is a small class in `burpi/hal/`:

```python
from burpi.hal.base import Sensor

class MySensor(Sensor):
    def read(self) -> float | None:   # °C, or None if there's no valid reading
        ...
```

Register it in `SENSOR_DRIVERS` or `ACTOR_DRIVERS` in `burpi/hal/__init__.py`, and it can be used
from any profile with `driver = "my_sensor"`. Heaters implement `_apply(percent)`, switches
implement `_apply(on)`.

## Recipes

Recipes are JSON files with a list of steps:

| type | fields | what happens |
|---|---|---|
| `heat` | `target` | heat to target, continue automatically |
| `rest` | `target`, `minutes` | heat to target, then hold; timer starts when target is reached |
| `action` | `message`, optional `target` | ask the brewer to do something; waits for **Done** |
| `boil` | `minutes`, `power`, `hops[]` | bring to a boil, boil at `power` %, alert for each hop (`minutes` before end) |
| `cool` | `target` | heaters off, continue when at or below target |

Every step can set `pumps: true/false`. See [`recipes/`](recipes/) for examples.

## API

BurPi only answers devices on the local network, and refuses host names it doesn't know (to stop
DNS rebinding). Commands (`POST`/`DELETE`) must send the header `X-BurPi: 1`, so a web page on
another site can't make your browser switch on the heaters. Add VPN ranges or extra host names
under `[security]` in the profile.

Everything the UI does goes through a small JSON API, so other tools can use it too:

| | |
|---|---|
| `GET /api/state` | full state snapshot |
| `GET /api/stream` | the same snapshot as Server-Sent Events, ~1/s |
| `GET /api/history/<kettle>` | temperature history `[process_s, temp, target, power%]` |
| `POST /api/kettles/<id>` | `{"mode": "auto", "target": 66}`, `{"mode": "power", "power": 80}`, `{"pumps": true}` |
| `POST /api/switches/<id>` | `{"on": true}` |
| `POST /api/session/start` | `{"recipe_id": "..."}` |
| `POST /api/session/<action>` | `pause`, `resume`, `next`, `confirm`, `stop`, `clear` |
| `POST /api/stop` | emergency stop: everything off |
| `POST /api/faults/ack` | acknowledge safety faults |
| `GET/POST/DELETE /api/recipes[/<id>]` | list, read, save, delete |
| `POST /api/recipes/import` | BeerXML in the request body |
| `/api/brews/...` | the brew log: list, details, downloads, USB export, see [docs/brew-log.md](docs/brew-log.md#api) |
| `/api/brewfather/...` | Brewfather sync (BurPi Pro, else `402`), see [docs/brewfather.md](docs/brewfather.md#api) |
| `GET/POST/DELETE /api/license` | BurPi Pro license status, add a key (`{"key": "BURPI1-…"}`), remove it |

## Development

```bash
python3 -m pytest          # control, safety, sessions, BeerXML, Brewfather, HTTP API
python3 -m burpi --sim --speed 60 -v
```

The UI is plain HTML/CSS/JS modules in `web/` — edit and reload, no build step.

## Support BurPi

BurPi is free and stays free. If it makes your brew days better and you'd like to help pay for the
server and domain, a small donation of 1–10 $ on [Ko-fi](https://ko-fi.com/Demo86) is very welcome.
You'll also find the link, and a QR code on the touch screen, under **Settings > Support BurPi**.

## License

MIT. Contributions welcome: profiles and drivers for more machines, translations, and brew-day ideas.
See [CONTRIBUTING.md](CONTRIBUTING.md).
