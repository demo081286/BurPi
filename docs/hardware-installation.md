# Hardware installation guide

How to put BurPi in place of the stock controller on these machines:

- [KegLand BrewZilla 35 L Gen 3.1.1](#brewzilla-35-l-gen-311)
- [Speidel Braumeister 50 L with two pumps](#braumeister-50-l-with-two-pumps)
- [Speidel Braumeister PLUS 50 L with one pump](#braumeister-plus-50-l-with-one-pump)
- [Speidel Braumeister 20 L](#braumeister-20-l)
- [Beer Brew 30 and 60](#beer-brew-30-and-60)

For another machine, read the shared chapters here together with the general
[retrofit guide](retrofit.md).

## Read this first: certified electrician, no liability

> ⚠️ **The installation must be done by a certified electrician.** This applies to everything in
> this guide that carries mains voltage: opening the machine, building the control box, connecting
> it, testing it, and any later change. In Norway, use a company listed in *Elvirksomhetsregisteret*.
> Under the Norwegian rules, people who repair electrical equipment need a relevant trade
> certificate ([DSB guidance, § 8][dsb]). Other countries have their own rules.
>
> **No liability.** This guide, the machine profiles and the BurPi software are provided "as is",
> without warranty of any kind. To the fullest extent permitted by law, the BurPi project, its
> authors and its contributors are not liable for any injury, death, fire, damage to property or
> equipment, lost beer, lost warranty or insurance cover, or any other loss that comes from using
> them, or from errors or omissions in them. You use them at your own risk. See also the
> [license](../LICENSE).
>
> **You are changing an approved appliance.** Expect the manufacturer's warranty and the machine's
> CE conformity not to cover it any more. The electrician who does the work decides how it is built
> and tested, and local regulations always win over this guide.

This guide is information for that electrician and for planning and buying parts. **Nobody has
reported building these exact designs yet.** They come from manuals and datasheets, not from a
tested machine. Anything we could not confirm is marked **Not confirmed**: check it on the machine
before relying on it.

## The supply: 1-phase, 230 V, 16 A

Every example assumes one 230 V, 16 A circuit that the brewer has to itself.

| Machine | Rated heating power | Current at 230 V | Current at 253 V (+10 %) | On 16 A |
|---|---|---|---|---|
| Braumeister 20 L | 2000 W | 8.7 A | 9.6 A | OK |
| BrewZilla 35 L Gen 3.1.1 | 1900 + 500 W | 10.4 A | 11.5 A | OK |
| Beer Brew 30 | 2500 W | 10.9 A | 12.0 A | OK |
| Beer Brew 60 | 3000 W | 13.0 A | 14.3 A | OK, nothing else on the circuit |
| Braumeister 50 L | 3200 W | 13.9 A | 15.3 A | OK, nothing else on the circuit |

The pumps, the Pi and the control supply add less than 0.5 A in total. The 253 V column assumes that
the element is rated at 230 V, so its current follows the voltage. That leaves the 50 L Braumeister
close to the limit.

**The 65 L BrewZilla does not fit.** Its [three elements add up to 3500 W][kl65], which is 15.2 A at
230 V and 16.7 A at 253 V. Leave the 500 W element disconnected, or use a larger circuit.

### 2.5 mm² cable, and where it isn't enough

Use 2.5 mm² copper for all new wiring that carries element current: supply cable, box wiring, element
cables and earth. One [H07RN-F datasheet][cable] rates 2.5 mm² at 25 A on single phase and 1.5 mm² at
16 A, in free air at 30 °C. Bundled, coiled or warm cable carries less.

The cable is only one part of the circuit. These parts can be weaker than 2.5 mm² cable:

- **C13/C14 mains connectors** (the usual "kettle lead") are rated 10 A. That is too little for every
  machine here except the 20 L Braumeister, which comes close to it. Use a fixed cable through a gland, or a 16 A C19/C20 connector.
- **Hirschmann STAK connectors**, found on Braumeisters, are rated 16 A but take
  [at most 1.5 mm²][stak]. The original element cables can be used, but changing to 2.5 mm² is better
  where it is possible: see [element cables on the Braumeister](#element-cables-on-the-braumeister).
  Don't force 2.5 mm² into these plugs. Use a different 16 A connector.
- **Schuko plugs and sockets** are marked 16 A, but worn contacts get hot after hours at 13–14 A. For
  the 3000 W and 3200 W machines, prefer a blue 16 A CEE (IEC 60309) plug and socket.
- **Household extension leads.** Speidel allows [at most 3 m of extension cord and no cable
  reel][bm2020].

Use 0.5–0.75 mm² wire for the 24 V control circuits and the sensor.

### Both conductors may be live

Many Norwegian homes have a 230 V **IT** supply [with no neutral][it-net]: the 230 V is between two
phases. A Schuko plug can also be turned around. So never treat the "N" wire as safe:

- Disconnect **both** conductors, with a 2-pole RCBO and a 2-pole contactor.
- An SSR switches only one conductor. With the SSR off, the element can still be live to earth.
- On an IT or TT supply, the electrician must choose an RCBO with overcurrent protection in both
  poles.

## The BurPi control box

All the machines use the same box. Only the number of SSRs, pump relays and the sensor change.

![Wiring overview: mains, safety chain and Pi outputs](img/wiring-overview.svg)

Why it is built this way:

- **An SSR usually fails switched on.** Omron says short-circuit failure is the
  [main failure mode][omron] and asks for a contactor or breaker that removes the load when it
  happens. BurPi can't switch off a shorted SSR. The contactor **K1** can.
- **The thermal cut-out opens K1.** That works even if the Pi, BurPi and an SSR have all failed. The
  cut-out carries only the coil current (about 0.1 A), not the element current.
- **K1 stays off until someone presses Start.** It holds itself in through an auxiliary contact, so
  heating doesn't return by itself after a power cut or when the cut-out cools down.
- **A driver chip (ULN2803A) sits between the Pi and the 24 V side.** The recommended SSR needs
  4–32 V on its input, which a 3.3 V pin can't give. The driver is off while its input is low or open.
- **The Pi stays on when K1 opens**, so the screen still works. The Pi can't see that K1 is open: if
  it is heating, BurPi reports "no temperature rise" after about 10 minutes.

> **Press Stop in BurPi before you press Start on the box.** If BurPi is asking for heat when K1
> closes, the elements come on at once.

### Everything normally open

**Rule: the elements and pumps have power only while something actively holds them on.** Use the
normally open (NO) contacts of K1, its auxiliary contact and every pump relay. On a relay with both
kinds, use the pair marked NO (usually 11 and 14), never NC (12). The emergency stop and the thermal cut-out are the other
way round, normally closed, so a press, a trip or a broken wire opens the chain.

An SSR has no normally open contact. It is off without a signal, but can fail switched on. That is why
K1, a real contactor with normally open contacts, sits in front of every SSR.

| What happens | What removes the heat |
|---|---|
| Power cut | K1 drops out, and stays out until someone presses Start |
| 24 V supply fails, or a wire in the safety chain breaks | K1 drops out |
| Pi loses power or restarts | The driver inputs go low: SSRs and pump relays switch off |
| BurPi crashes or hangs | systemd stops it within about 10 seconds and switches every output off |
| An SSR fails switched on | The thermal cut-out opens K1, or someone presses the emergency stop |
| **The whole Pi freezes with an output on** | The hardware watchdog below. If that fails too, the thermal cut-out or the emergency stop |

The last row matters because normally open contacts alone don't help there: a frozen Pi can keep its
pin high, and that holds the SSR on. Turn on the Pi's [hardware watchdog][wd], which restarts a frozen
Pi:

```bash
sudo mkdir -p /etc/systemd/system.conf.d
printf '[Manager]\nRuntimeWatchdogSec=10\n' | sudo tee /etc/systemd/system.conf.d/watchdog.conf
sudo reboot
systemctl show -p RuntimeWatchdogUSec    # after the restart: should show 10s
```

K1 stays closed in the rows where only the outputs switch off. After a restart BurPi comes back paused
with the heaters off.

### Safety chain (24 V DC)

```
+24 V ─► emergency stop (NC) ─► thermal cut-out (NC) ─┬─► Start button (NO) ──┬─► K1 coil ─► 0 V
                                                      └─► K1 auxiliary (NO) ──┘
```

If the machine has more than one cut-out, wire them in series.

**Find out how the stock cut-out is wired before you remove the controller:**

| Stock wiring | What to do |
|---|---|
| In series with the element's mains wire | Leave it exactly as it is, and add a second cut-out for the K1 chain |
| To low-voltage terminals on the controller board (BrewZilla 3.1.1) | **It does nothing once the board is gone.** Move it to the K1 chain |
| None, or you can't tell | Fit a new one for the K1 chain |

Check with a multimeter that it is closed when cold. A new cut-out must sit on the element plate or
housing, be rated for the temperature there, and open well before anything is damaged. Around
120–130 °C is a common starting point, but the electrician must choose it for the actual machine.
Prefer a type with manual reset.

### Pi connections

BCM pin numbers, the same in every profile in this guide:

| Function | Pi pin | ULN2803A | Goes to |
|---|---|---|---|
| Element 1 | GPIO17 (pin 11) | IN1 → OUT1 | SSR 1, A2− |
| Element 2 | GPIO27 (pin 13) | IN2 → OUT2 | SSR 2, A2− |
| Pump 1 | GPIO22 (pin 15) | IN3 → OUT3 | Pump relay 1, coil − |
| Pump 2 | GPIO23 (pin 16) | IN4 → OUT4 | Pump relay 2, coil − |
| Ground | GND (pin 6) | GND | 0 V of the 24 V supply |
| – | – | COM | +24 V |

A1+ on each SSR and coil + on each pump relay go to +24 V. The driver sinks current when the pin is
high, so keep BurPi's default `active_high = true`.

**Never connect 24 V to a Pi pin.** Sensor wiring is in [sensors.md](sensors.md) and, for the
MAX31865, in [hardware.md](hardware.md#wiring-the-pi-bcm-pin-numbers-matching-configbraumeister-plus-50toml).

## Recommended parts

Examples you can order from RS, a distributor with shops in many countries. The links go to the UK
shop. In most countries, searching your local RS shop (such as `no.rs-online.com`) for the stock
number finds the same product. We checked in December 2026 that each page matches the part, but **not
that it is in stock**.

Equivalent parts from a known brand are fine. We get nothing for listing these, and haven't tested
them together. Let the electrician approve the list before you order.

### On the mains side

| Part | Product | RS stock no. | Why this one |
|---|---|---|---|
| RCBO, 2-pole, 16 A, 30 mA, **type A** | [ABB DS201 M B16 A30](https://uk.rs-online.com/web/p/rcbos/2016959) | 201-6959 | Fault current and overload in one unit |
| The same for IT/TT supplies | [ABB DS202C B16 A30](https://uk.rs-online.com/web/p/rcbos/7673810) | 767-3810 | Two protected poles: have the electrician confirm. RS is phasing out similar DS202C models, so it may be hard to get |
| Contactor K1, **2 normally open (NO) contacts**, 24 V coil | [Finder 22.32.0.024.4320](https://uk.rs-online.com/web/p/contactors/7892708) | 789-2708 | 25 A per pole (AC-1), [3 mm contact gap][f22] |
| Auxiliary contact for K1 | [Finder 022.33](https://uk.rs-online.com/web/p/auxiliary-contacts/7761563) | 776-1563 | 2 NO. Holds K1 in after Start |
| SSR, one per element | [Carlo Gavazzi RGC1A60D32KKE](https://ie.rs-online.com/web/p/solid-state-relays/2010830) (Irish shop) | 201-0830 | Zero-cross, [30 A at 40 °C][rgc], built-in heat sink |
| Pump relay, one per pump | [Finder 38.51.7.024.0050](https://uk.rs-online.com/web/p/electromechanical-interface-relays/3864419) | 386-4419 | Mechanical 6 A relay with 24 V DC coil. Use the normally open contact |

**Why the 30 A SSR and not a cheaper 25 A one?** Both carry the load. But in a short circuit, the
breaker has to trip before the SSR is destroyed. Carlo Gavazzi's [coordination table][rgc] pairs the
RGC..32 with an ABB S201-B16 breaker (2.5 mm² wire, at least 3 m from breaker to load and back). For
the RGC..25, the largest B-curve breaker listed is 13 A. The table covers those MCBs, not the RCBO
above, so the electrician should confirm the final pair.

**Why a mechanical relay for the pump?** The pumps use 6–27 W, only 0.03–0.12 A. The SSR above needs
[at least 0.5 A][rgc] to work properly, and leaks a little when off.

**Avoid** unbranded "SSR-25 DA" and "SSR-40 DA" modules, whose real ratings are unknown, and hobby
relay boards for the elements. Many of those boards also switch on when the pin is low.

### Cable and connectors

| Part | Product | RS stock no. | Notes |
|---|---|---|---|
| Supply cable, 3 × 2.5 mm² with earth | [Lapp H07RN-F 3G2.5](https://uk.rs-online.com/web/p/power-cable/8179006) | 817-9006 | 50 m reel. Buy it by the metre elsewhere if you need less |
| Element cable, 3 × 2.5 mm² with earth, 180 °C | [Lapp ÖLFLEX HEAT 180 SiHF 3G2.5](https://uk.rs-online.com/web/p/power-cable/7142325) | 714-2325 | Silicone, 50 m reel. For the hot area under the kettle. It is soft, so protect it from sharp edges |
| Mains plug, blue CEE, 16 A | [ABB 216EP6](https://my.rs-online.com/web/p/industrial-power-connectors/1358536) (Malaysian shop) | 135-8536 | 230 V, 2P+E, IP44 |
| Matching cable socket | [ABB 216EC6](https://uk.rs-online.com/web/p/industrial-power-connectors/1358538) | 135-8538 | For an extension. The electrician fits a wall socket |
| 16 A element connector, box side | [Neutrik NAC3FX-W-TOP](https://uk.rs-online.com/web/p/mains-plugs/1974992) | 197-4992 | Female, on the live side. Takes [1.0–2.5 mm²][nacf] |
| 16 A element connector, kettle side | [Neutrik NAC3MPX-TOP](https://uk.rs-online.com/web/p/industrial-power-connectors/1974993) | 197-4993 | Male panel inlet with flat tabs, for [2.5 mm²][nacm] |
| Cable gland M20, 10–14 mm | [RS PRO nylon, IP68](https://uk.rs-online.com/web/p/cable-glands/8229638) | 822-9638 | One per cable. Measure the cable first |
| Ferrules, 2.5 mm² | [RS PRO, 100 pcs](https://uk.rs-online.com/web/p/bootlace-ferrules/1787316) | 178-7316 | For stranded wire in screw terminals |
| Terminal block | [Phoenix Contact UT 2,5](https://uk.rs-online.com/web/p/din-rail-terminal-blocks/6273737) | 627-3737 | Takes up to 4 mm² |
| Earth terminal block | [Phoenix Contact UT 2,5-PE](https://uk.rs-online.com/web/p/din-rail-terminal-blocks/6273743) | 627-3743 | Takes up to 4 mm² |

The two Neutrik parts mate with each other. They are our suggestion for replacing a Hirschmann plug
when you change to 2.5 mm². **Not confirmed:** whether they fit in the space on your machine. Keep them
away from hot surfaces.

### On the low-voltage side

| Part | Product | RS stock no. | Notes |
|---|---|---|---|
| 24 V DC supply | [Mean Well HDR-15-24](https://uk.rs-online.com/web/p/din-rail-power-supplies/1457862) | 145-7862 | 0.63 A, DIN rail. Runs K1, the SSR inputs and the pump relays |
| Supply for a Pi 5 | [Raspberry Pi 27 W, EU plug](https://uk.rs-online.com/web/p/raspberry-pi-power-supplies/0219261) | 219-261 | 5.1 V, 5 A. Connect it before K1, so the Pi stays on |
| Supply for a Pi 4 | Raspberry Pi 15 W USB-C, EU plug | – | 5.1 V, 3 A. RS is dropping it: buy it from a Raspberry Pi reseller |
| Driver | [ST ULN2803A](https://uk.rs-online.com/web/p/darlington-pairs/1686833) | 168-6833 | 8 channels, 50 V. [2.4 V on the input][uln] is enough for 200 mA, and we need far less |
| Emergency stop | [Schneider XB4BS8442](https://uk.rs-online.com/web/p/emergency-stop-push-buttons/7951306) | 795-1306 | 1 NC contact, twist to release |
| Start button | [Schneider XB4BA31](https://uk.rs-online.com/web/p/push-button-complete-units/3308638) | 330-8638 | Green, spring return, 1 NO contact |
| Thermal cut-out, 120 °C, manual reset | [RS PRO bimetal, NC](https://uk.rs-online.com/web/p/thermostatic-switches/2228261) | 222-8261 | 16 A at 250 V. 120 °C is a starting point: see [Safety chain](#safety-chain-24-v-dc) |
| PT1000 board (Braumeister) | [Adafruit 3648](https://us.rs-online.com/product/adafruit-industries/3648/72493815/) (US shop) | 72493815 (US) | MAX31865 with 4300 Ω. **Not Adafruit 3328** (RS 288-1850): that is the PT100 version. Easier to find at an [electronics hobby shop][ada] |
| DS18B20 probe (BrewZilla, Beer Brew) | [Adafruit 642](https://us.rs-online.com/product/adafruit-industries/642/70928405/) (US shop) | 70928405 (US) | Stainless, with heat-resistant PTFE cable. Use it in a thermowell |
| ADC board, only for a stock NTC sensor | [DFRobot DFR0553](https://za.rs-online.com/web/p/analogue-development-tools/2163761) (South African shop) | 216-3761 | ADS1115. Power it from 3.3 V, see [sensors.md](sensors.md#ntc-thermistor-wiring-ads1115) |

RS also has a cheaper DS18B20 probe, [DFRobot DFR0198](https://uk.rs-online.com/web/p/sensor-development-tools/2049893)
(204-9893). Its PVC cable should stay below 100 °C, so don't use it where the cable can touch a
boiling kettle.

### Enclosure

A 400 × 300 × 200 mm steel box, such as the
[RS PRO IP66 wall box](https://uk.rs-online.com/web/p/wall-boxes/7755808) (775-5808), is a reasonable
starting size. Check with the electrician that everything fits with room for cooling, and whether you
need to order a mounting plate and DIN rail as well.

An SSR gives off roughly 1–1.5 W per amp, so expect 15–20 W of heat at 14 A.

- Mount the SSRs upright on the DIN rail with the free space the datasheet asks for.
- Check the temperature inside the closed box after an hour at full power. The SSR's 30 A rating is
  for 40 °C, and drops above that.
- Keep mains and low-voltage wiring apart, with a partition or separate ducts.
- Earth the box if it is metal, and always earth the kettle.
- Put the box beside or above the kettle, away from steam and spills, with the glands facing down.

## Before you remove the stock controller

1. Unplug the machine. Photograph the wiring, the rating plate and the pump label.
2. Label every wire. **Don't trust the colours.**
3. Measure each element, disconnected at both ends. The resistance tells you its power:

   | Element at 230 V | 500 W | 1000 W | 1300 W | 1500 W | 1900 W | 2000 W | 3000 W | 3200 W |
   |---|---|---|---|---|---|---|---|---|
   | Resistance | 106 Ω | 53 Ω | 41 Ω | 35 Ω | 28 Ω | 26 Ω | 18 Ω | 17 Ω |

4. Read the pump's voltage from its label. The pump relay is for a 230 V AC pump. A low-voltage pump
   needs its own supply.
5. [Identify the sensor](sensors.md#identify-a-sensor).
6. Find the thermal cut-out and note which of the three ways it is wired.

## BrewZilla 35 L Gen 3.1.1

| | | Source |
|---|---|---|
| Elements | 1900 W + 500 W, switched separately | [KegLand][kl35] |
| Pump | One, 220–240 V | [Replacement pump][klpump] |
| Sensor | NTC thermistor, values **not confirmed** | [Board instructions][klboard], [spare part][klntc] |
| Thermal cut-out | Goes to the controller board, not in series with the elements | [Board instructions][klboard] |
| Profile | [`brewzilla-35-gen-3.toml`](../config/brewzilla-35-gen-3.toml) | |

KegLand's drawing of the 3.1/3.1.1 power board gives these terminals, numbered as in the drawing:

| Terminals | Stock function | With BurPi |
|---|---|---|
| 4, 3 | Thermal cut-out | **K1 safety chain**, in series with the emergency stop |
| 2, 1 | Thermistor | Not used with a DS18B20, or to an ADS1115 |
| 9, 8 | Heating elements | One to SSR 1 (1900 W), the other to SSR 2 (500 W). Measure to see which is which |
| 5 | AC live | From K1, pole 1 |
| 6 | AC neutral | From K1, pole 2 |
| 7 | Common | Trace it before use: **not confirmed** which loads share it |

Parts: 2 SSRs, 1 pump relay, 1 temperature sensor.

- **The cut-out is the trap on this machine.** Its two wires go to low-voltage terminals. If you
  remove the board and leave them hanging, the machine has no dry-boil protection. Its contact rating
  is not published. If it isn't marked for at least 24 V DC and 0.1 A, fit a new one.
- **Scorching.** KegLand says to use [only the 500 W element][klman] while the malt pipe is in,
  because the 1900 W element may scorch. BurPi gives all elements in a kettle the same power
  percentage and can't yet pick one per step. To follow KegLand's advice, add a switch rated for the
  current in the 1900 W element's circuit, and switch it off during the mash.
- If the pump has its own switch, leave it on so that BurPi controls the pump.

## Braumeister 50 L with two pumps

### Element cables on the Braumeister

This applies to every Braumeister in this guide.

**The original element cables can be used, but changing to 2.5 mm² is better where it is possible.**
We don't know how the cables are fixed to the elements, or their size (**not confirmed**: look for
the size printed on the cable). On some machines it may not be possible to change them.

- **Keeping the original cable:** leave it as Speidel made it, with its original plug and length, and
  let it carry only the element or elements it was made for. BurPi doesn't raise that current. The
  electrician must check that the cable and plug are undamaged and don't get hot at full power.
- **Changing it:** use 2.5 mm² heat-resistant cable, with a 16 A connector that takes 2.5 mm²
  (see [Cable and connectors](#cable-and-connectors)).
- **All new wiring** (supply cable, control box, any extension of an element cable) is 2.5 mm².

Speidel designed the original cable for the original machine, which is a good reason to trust it at
its original load. The machine's CE marking does not cover the converted machine, so it doesn't
replace the electrician's check.

Current, to compare with the cable you find:

| What the cable carries | At 230 V | At 253 V |
|---|---|---|
| One 1300 W coil | 5.7 A | 6.2 A |
| One 1600 W coil | 7.0 A | 7.7 A |
| One 2000 W coil | 8.7 A | 9.6 A |
| Both coils of a 50 L, 3200 W | 13.9 A | 15.3 A |

For comparison, one datasheet rates 1.5 mm² cable at [16 A in free air][cable] and 2.5 mm² at 25 A.
If a single 1.5 mm² cable carries both coils, the margin is small, so change that one if you can.

### Wiring and parts

| | | Source |
|---|---|---|
| Elements | 2 heating coils, 3200 W in total | [2017 manual][bm2017] |
| Pumps | 2 × 9 W (2 × 23 W on [early machines][bm2007]) | [2017 manual][bm2017] |
| Sensor | PT1000, 2-wire | [CraftBeerPi example][cbpi] (on a 20 L) |
| Thermal cut-out | **Not confirmed**: look for one, fit one if missing | |
| Profile | [`braumeister-plus-50.toml`](../config/braumeister-plus-50.toml) | |

Parts: 2 SSRs, 2 pump relays, 1 MAX31865 board (PT1000 version).

- **Connectors.** A [CraftBeerPi conversion of a 20 L Braumeister][cbpi] plugs into the stock cables
  with a Hirschmann STAK 200 (heater), a STAK 2 (pump) and a Binder 99-0406-00-03 (sensor). That lets
  you keep the kettle side unchanged. **Not confirmed** for the 50 L.
- **Earth.** The same write-up found an earth connection only in the pump plug, and strongly
  recommends an earth wire from the heater plug to the kettle too. Check it on your machine.
- **Coil power.** The two coils may differ: Speidel sells a [1.3 kW][coil50] and a [2 kW][coil2050]
  spare coil for this size. Measure both and set `watts`. The profile assumes 1600 W each, which
  gives the right total.
- Speidel's 50 L controllers for one and for two pumps are [separate products][ctl2]. Count the pumps
  before you buy parts.

## Braumeister PLUS 50 L with one pump

| | | Source |
|---|---|---|
| Elements | 3200 W in total. Number of coils **not confirmed** | [Speidel shop][bmplus] |
| Pump | 1 × 27 W, adjustable speed | [Speidel shop][bmplus] |
| Sensor | Assumed PT1000, 2-wire: **not confirmed**, measure it | |
| Thermal cut-out | **Not confirmed**: look for one, fit one if missing | |
| Profile | [`braumeister-plus-50-1-pump.toml`](../config/braumeister-plus-50-1-pump.toml) | |

Parts: 2 SSRs (one if there is a single coil), 1 pump relay, 1 MAX31865 board (PT1000 version).

- **Pump speed** is set with a [knob on the pump][bmde]. BurPi only switches the pump on and off, so
  leave the knob at Speidel's mark. Don't use an SSR or a dimmer to control the speed.
- **Pump wiring.** Speidel's [controller replacement sheet][ctl1] shows a pump with L, N and earth
  terminals, which suggests a 230 V pump. Confirm it on the label.
- **Single coil:** leave out SSR 2, remove `heater_2` from the profile and set `heater_1` to 3200 W.
  One RGC1A60D32KKE can carry the 13.9 A. See [element cables](#element-cables-on-the-braumeister).
- Speidel says its own controller swap may only be done by a certified electrician, and that the
  machine must then be [tested to DIN EN 60335][ctl1]. Ask for the same tests here.

## Braumeister 20 L

Speidel's sizes are 10, 20, 50 L and up. We found no 25 L model: the 20 L is the one that holds
[up to 25 L][bm2017], so this chapter covers it.

| | | Source |
|---|---|---|
| Element | One heating coil, 2000 W | [2017 manual][bm2017], [2020 manual][bm2020] |
| Pump | One: 9 W, or 27 W on the newer PLUS | [2017 manual][bm2017], [2020 manual][bm2020] |
| Sensor | PT1000, 2-wire | [CraftBeerPi example][cbpi] |
| Thermal cut-out | **Not confirmed**: look for one, fit one if missing | |
| Profile | [`braumeister-20.toml`](../config/braumeister-20.toml) | |

Parts: 1 SSR, 1 pump relay, 1 MAX31865 board (PT1000 version). Leave out SSR 2 and pump relay 2.

- **Connectors.** This is the size used in the [CraftBeerPi conversion][cbpi] (a 2015 machine). It
  plugs into the stock cables with a Hirschmann STAK 200 (heater), a STAK 2 (pump) and a Binder
  99-0406-00-03 (sensor), so the kettle side can stay as it is. Newer machines may differ.
- **Earth.** It found an earth connection only in the pump plug, and strongly recommends an earth wire
  from the heater plug to the kettle. Check it on your machine.
- **Pump.** That conversion switches the pump with an SSR. This guide uses a relay with a normally
  open contact instead. If the pump has a speed knob, leave it at Speidel's mark.
- Speidel asks for [at least a 10 A fuse][bm2017] with an RCD for this size. 16 A is fine with
  2.5 mm² cable. The original heater cable can be used: see
  [element cables](#element-cables-on-the-braumeister).

## Beer Brew 30 and 60

| | Beer Brew 30 | Beer Brew 60 | Source |
|---|---|---|---|
| Total power | 2500 W | 3000 W | [Manual][bbman] |
| Elements | 1500 W + 1000 W on the [Basic][bbwiki] | Probably 2000 W + 1000 W: **not confirmed** | See below |
| Pump | 6 W, up to 11 l/min | Similar | [Manual][bbman] |
| Sensor | **Not confirmed** | **Not confirmed** | |
| Thermal cut-out | **Not confirmed** | **Not confirmed** | |
| Profile | [`beer-brew-30.toml`](../config/beer-brew-30.toml) | [`beer-brew-60.toml`](../config/beer-brew-60.toml) | |

Parts: 2 SSRs, 1 pump relay, 1 temperature sensor.

- **Basic or Automatic.** The Basic has a [thermostat knob and a switch for each element][bbbasic].
  The Automatic has a controller board. The split above is documented for the 30 Basic only. For the
  60, it is a guess from an owner who describes [2000 W and 3000 W settings][bb60owner]. Measure the
  elements and set `watts`.
- **Basic:** take the thermostat out of the element circuit, or set it to maximum and leave it as an
  extra limit. Leave the element switches on. A Basic without a pump needs no pump relay: remove
  `pump` from the profile.
- **Automatic:** find out whether the cut-out goes to the board or is in series with the elements,
  before you remove the board.
- **Sensor:** a DS18B20 in a thermowell avoids having to identify the stock one.
- **Scorching:** a club that uses the 30 Basic reports that wort [tends to burn on][bbwiki], because
  the heated area is small. Keep the pump running while heating, and heat gently with grain in.

## Testing before the first brew

For the electrician. Stop at the first failure.

**Unplugged**

1. Earth continuity from the plug's earth pin to the kettle, the pump and a metal box.
2. Insulation resistance from both supply conductors to earth. Disconnect the electronics first.
3. All terminals tightened to the datasheet torque.

**Powered, elements disconnected**

4. The RCBO's test button trips it, and a tester confirms the trip time.
5. K1 stays off until Start is pressed, and doesn't come back by itself after a power cut.
6. The emergency stop opens K1. So does disconnecting one wire of the thermal cut-out.
7. In BurPi, each element and pump output switches the right SSR or relay. None switches on while the
   Pi starts, restarts or is shut down, and all of them switch off if you unplug the Pi's supply while
   they are on.
8. Unplugging the sensor makes BurPi lock the heaters within a few seconds.

**With water in the kettle**

9. Run the "Quick test (water)" recipe and compare the temperature with a trusted thermometer.
10. Measure the current at full power against the [table](#the-supply-1-phase-230-v-16-a).
11. After an hour at full power, check the plug, the terminals, the SSRs and the air in the box for
    heat.

Stay with the machine whenever it is heating, and unplug it when you're done.

Then please [share your machine](retrofit.md#5-share-your-machine): what you measured can replace a
"Not confirmed" here.

[dsb]: https://www.dsb.no/elsikkerhet/kvalifikasjoner-foretak-og-virksomhet/veiledning-til-forskrift-om-elektroforetak-mv/
[it-net]: https://industrialmonitordirect.com/blogs/knowledgebase/norway-230v-it-supply-vs-400v-3-phase-transformer-solution
[cable]: https://www.elandcables.com/eland/media/assets/product-pdf/h07rn-f-bs-en-50525-2-21-flexible-rubber-cable.pdf
[stak]: https://www.belden.com/products/connectors/industrial-connectors/power-connectors/stak-2
[wd]: https://dri.es/node/5771
[nacf]: https://docs.rs-online.com/2315/A700000006626468.pdf
[nacm]: https://docs.rs-online.com/0529/A700000006626472.pdf
[omron]: https://www.ia.omron.com/product/cautions/18/safety_precautions.html
[rgc]: https://www.gavazziautomation.com/fileadmin/images/PIM/DATASHEET/ENG/rgc.pdf
[f22]: https://cdn.findernet.com/app/uploads/T2232_34TEN.pdf
[uln]: https://www.onsemi.com/download/data-sheet/pdf/uln2803-d.pdf
[ada]: https://www.adafruit.com/products/3648
[kl35]: https://kegland.eu/products/brewzilla-35l-gen-3-1-1
[kl65]: https://www.kegland.com.au/brewzilla-65l-gen-3.html
[klman]: https://cdn.shopify.com/s/files/1/0094/8192/files/BrewZilla_35L_-_Instruction_Manual.pdf
[klboard]: https://www.kegland.com.au/cdn/shop/files/Brewzilla-Gen-3.1_-_Board_Upgrade.pdf
[klpump]: https://morebeer.com/products/replacement-pump-brewzilla-gen-3-220v
[klntc]: https://kegland.com.au/products/brewzilla-gen3-replacement-thermistor-temperature-probe
[bm2007]: https://www.brauundrauchshop.ch/data/html/bedienungsanleitungbraumeister50l66910ab2007.pdf
[bm2017]: https://www.speidels-braumeister.de/files/braumeister/downloads/service/betriebsanleitung/en/manual-braumeister-10l-20l-50l-en-2017.pdf
[bm2020]: https://www.melkkobrew.fi/files/products/MAN-braumeister-10-20-50-2020-S1.pdf
[bmde]: https://www.speidels-braumeister.de/files/braumeister/downloads/service/bedienungsanleitung-generiert-10-20-50-100/_Betriebsanleitung_Braumeister_10_20_50_100_Liter_DE.pdf
[bmplus]: https://shop.speidels-braumeister.de/en/50-litre-braumeister/50-litre-braumeister-plus1
[ctl1]: https://shop.speidels-braumeister.de/en/accessories/spare-parts/update-set-controll-unit-bm50-one-pump
[ctl2]: https://shop.speidels-braumeister.de/en/accessories/spare-parts/update-set-controll-unit-bm50-2-pumps
[coil50]: https://shop.speidels-braumeister.de/en/accessories/spare-parts/heating-coil-50-litre-braumeister
[coil2050]: https://shop.speidels-braumeister.de/en/accessories/spare-parts/heating-coil-20-50-litre-braumeister
[cbpi]: https://openbrewing.gitbook.io/craftbeerpi4_support/readme/examples/example-braumeister
[bbman]: https://www.manualslib.com/manual/1329179/Saice-Beer-Brew-30.html?page=7
[bbbasic]: https://www.beergear.no/wp-content/uploads/Basic-som-vannvarmer-.pdf
[bbwiki]: https://kristianiabrygg.no/wiki/index.php/Beer_Brew_30_Basic
[bb60owner]: https://knutebrygg.blogspot.com/p/bryggeoppsett.html
