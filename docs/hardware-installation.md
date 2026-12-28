# Hardware installation guide

How to put BurPi in place of the stock controller on these machines:

- [KegLand BrewZilla 35 L Gen 3.1.1](#brewzilla-35-l-gen-311)
- [Speidel Braumeister 50 L with two pumps](#braumeister-50-l-with-two-pumps)
- [Speidel Braumeister PLUS 50 L with one pump](#braumeister-plus-50-l-with-one-pump)
- [Speidel Braumeister 20 L](#braumeister-20-l)
- [Beer Brew 30 and 60](#beer-brew-30-and-60)

**Buying parts?** Go straight to the [shopping list](#shopping-list). The control box is the same for
all of these machines.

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
cables and earth. The one exception is the short lead to a Hirschmann socket, described below. One [H07RN-F datasheet][cable] rates 2.5 mm² at 25 A on single phase and 1.5 mm² at
16 A, in free air at 30 °C. Bundled, coiled or warm cable carries less.

The cable is only one part of the circuit. These parts can be weaker than 2.5 mm² cable:

- **C13/C14 mains connectors** (the usual "kettle lead") are rated 10 A. That is too little for every
  machine here except the 20 L Braumeister, which comes close to it. Use a fixed cable through a gland, or a 16 A C19/C20 connector.
- **Hirschmann connectors**, found on Braumeisters, are rated 16 A but take
  [at most 1.5 mm²][stak]. Don't cut them off and don't force 2.5 mm² into them. Give the BurPi box
  matching sockets instead: see [plug-in connection](#plug-in-connection-on-the-braumeister).
- **Schuko plugs and sockets** are marked 16 A, but worn contacts get hot after hours at 13–14 A. For
  the 3000 W and 3200 W machines, prefer a blue 16 A CEE (IEC 60309) plug and socket.
- **Household extension leads.** Speidel allows [at most 3 m of extension cord and no cable
  reel][bm2020].

Use 0.5–0.75 mm² wire for the 24 V control circuits and the sensor.

### Both conductors may be live

Many Norwegian homes have a 230 V **IT** supply [with no neutral][it-net]: the 230 V is between two
phases. A Schuko plug can also be turned around. So never treat the "N" wire as safe:

- Disconnect **both** conductors, with a 2-pole RCBO and a 2-pole contactor.
- An SSR switches only one conductor. With the SSR off, the element can still be live to earth until
  K1 opens. BurPi opens K1 when it neither heats nor pumps, but **that is not isolation**: always pull
  the plug before you touch anything.
- On an IT or TT supply, the electrician must choose an RCBO with overcurrent protection in both
  poles.

## The BurPi control box

All the machines use the same box. Only the number of SSRs, pump relays and the sensor change. Every
part, with links, is in the [shopping list](#shopping-list).

![Wiring overview: mains, safety chain and Pi outputs](img/wiring-overview.svg)

Why it is built this way:

- **An SSR usually fails switched on.** Omron says short-circuit failure is the
  [main failure mode][omron] and asks for a contactor or breaker that removes the load when it
  happens. BurPi can't switch off a shorted SSR. The contactor **K1** can.
- **The thermal cut-out opens K1.** That works even if the Pi, BurPi and an SSR have all failed. The
  cut-out carries only the coil current (about 0.1 A), not the element current.
- **Nothing runs until someone presses Start.** Start pulls in a small relay, **KA**, which holds
  itself in. It drops out after a power cut, an emergency stop or a thermal trip, so heating doesn't
  return by itself when the power comes back or the cut-out cools down.
- **BurPi closes K1 only when it is needed**: while it heats, holds a temperature or runs a pump. It
  closes K1 half a second before the elements and opens it about 3 seconds after everything has
  stopped. K1 also opens on every safety fault in BurPi, which stops the pumps too, and at once if
  you use the stop button on the screen.
- **BurPi can't bypass the safety chain.** Its output is one more condition in series: it can keep K1
  open, but can't close K1 unless the emergency stop, the thermal cut-out and KA all allow it.
- **A driver chip (ULN2803A) sits between the Pi and the 24 V side.** The recommended SSR needs
  4–32 V on its input, which a 3.3 V pin can't give. The driver is off while its input is low or open.
- **The Pi stays on when K1 opens**, so the screen still works. The Pi can't see that K1 is open: if
  it is heating, BurPi reports "no temperature rise" after about 10 minutes.

> **Press Stop in BurPi before you press Start on the box.** If BurPi is asking for heat when K1
> closes, the elements come on at once.

### Everything normally open

**Rule: the elements and pumps have power only while something actively holds them on.** Use the
normally open (NO) contacts of K1, KA and every pump relay. On a relay with both
kinds, use the pair marked NO (usually 11 and 14), never NC (12). The emergency stop and the thermal cut-out are the other
way round, normally closed, so a press, a trip or a broken wire opens the chain.

An SSR has no normally open contact. It is off without a signal, but can fail switched on. That is why
K1, a real contactor with normally open contacts, sits in front of every SSR.

| What happens | What removes the heat |
|---|---|
| Power cut | K1 and KA drop out, and stay out until someone presses Start |
| 24 V supply fails, or a wire in the safety chain breaks | K1 and KA drop out |
| BurPi reports a safety fault, such as a lost sensor or too high a temperature | BurPi switches the SSRs off and opens K1 |
| Pi loses power or restarts | The driver inputs go low: K1, SSRs and pump relays switch off |
| BurPi crashes or hangs | systemd stops it within about 10 seconds and switches every output off |
| An SSR fails switched on | K1 opens when BurPi stops heating or finds the kettle too hot. If not, the thermal cut-out opens K1, or someone presses the emergency stop |
| **The whole Pi freezes with an output on** | The hardware watchdog below. If that fails too, the thermal cut-out or the emergency stop |

The last row matters because normally open contacts alone don't help there: a frozen Pi can keep its
pins high, and that holds K1 and the SSR on. Turn on the Pi's [hardware watchdog][wd], which restarts a frozen
Pi:

```bash
sudo mkdir -p /etc/systemd/system.conf.d
printf '[Manager]\nRuntimeWatchdogSec=10\n' | sudo tee /etc/systemd/system.conf.d/watchdog.conf
sudo reboot
systemctl show -p RuntimeWatchdogUSec    # after the restart: should show 10s
```

After a restart BurPi comes back paused with the heaters off and K1 open. KA stays in while the 24 V
supply is on, so K1 closes again when you resume in BurPi, without pressing Start.

### Safety chain (24 V DC)

```
+24 V ─► emergency stop (NC) ─► thermal cut-out (NC) ─┬─► Start button (NO) ───┬─► KA coil ─► 0 V
                                                      ├─► KA contact 1 (NO) ───┘
                                                      └─► KA contact 2 (NO) ─► K1 coil ─► ULN2803A OUT5
```

KA is a small 24 V relay with two changeover contacts. The emergency stop and the thermal cut-out
feed the K1 coil directly, so they open K1 even if KA sticks. The K1 coil takes about 0.1 A
([2.2 W][k1no]), and the driver chip handles that.

**Already have a box where K1 holds itself in?** It keeps working as before: K1 is then closed from
Start until the emergency stop. Nothing is connected to GPIO24.

If the machine has more than one cut-out, wire them in series.

**Find out how the stock cut-out is wired before you remove the controller:**

| Stock wiring | What to do |
|---|---|
| In series with the element's mains wire | Leave it exactly as it is, and add a second cut-out for the safety chain |
| To low-voltage terminals on the controller board (BrewZilla 3.1.1) | **It does nothing once the board is gone.** Move it to the safety chain |
| None, or you can't tell | Fit a new one for the safety chain |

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
| Contactor K1 | GPIO24 (pin 18) | IN5 → OUT5 | K1 coil −, see [Safety chain](#safety-chain-24-v-dc) |
| Ground | GND (pin 6) | GND | 0 V of the 24 V supply |
| – | – | COM | +24 V |

A1+ on each SSR and coil + on each pump relay go to +24 V. The K1 coil + goes to KA contact 2, **never
straight to +24 V**: that would bypass the emergency stop and the thermal cut-out. The driver sinks current when the pin is
high, so keep BurPi's default `active_high = true`.

**Never connect 24 V to a Pi pin.** Sensor wiring is in [sensors.md](sensors.md) and, for the
MAX31865, in [hardware.md](hardware.md#wiring-the-pi-bcm-pin-numbers-matching-configbraumeister-plus-50toml).

## Shopping list

**The control box is the same for every machine in this guide.** In Norway, start with the
[Elektroimportøren list](#norway-parts-from-elektroimportøren). Buy everything under
[the control box](#the-control-box-same-for-every-machine), then the few parts that
[depend on the machine](#parts-that-depend-on-the-machine).

These are examples you can order from shops in the EU. Most links go to the Irish RS shop, which is in
English. In other countries, search your local RS shop (such as `de.rs-online.com`, or
`no.rs-online.com` in Norway) for the RS number. We checked in December 2026 that the linked pages
match the parts, except where the notes say otherwise, but **stock changes**. Outside Europe, search
for the manufacturer's part number at a local supplier, and check that it suits your mains voltage.

Equivalent parts from a known brand are fine. We get nothing for listing these, and haven't tested
them together. Let the electrician approve the list before you order.

### The control box: same for every machine

#### Housing

| Part | Buy | Qty | Notes |
|---|---|---|---|
| **Control box**, steel, 400 × 300 × 200 mm | [RS PRO IP66 wall box](https://ie.rs-online.com/web/p/wall-boxes/7755808), RS 775-5808 | 1 | Comes with a mounting plate. See [Enclosure](#enclosure) |
| **DIN rail**, 35 mm | [RS PRO steel, 1 m](https://ie.rs-online.com/web/p/din-rails/0467416), RS 467-416 | 1 | Cut to length. Sold in packs of 4 |
| **Housing for the Pi**, for DIN rail | Pi 5: [enclosure at Kiwi Electronics][kiwi5case] (NL). Pi 4: [Italtronic 25.0410000.RP4](https://ie.rs-online.com/web/p/development-board-enclosures/1974302), RS 197-4302 | 1 | Keeps the Pi away from the mains wiring |
| **Cable gland** M20, 10–14 mm | [RS PRO nylon, IP68](https://ie.rs-online.com/web/p/cable-glands/8229638), RS 822-9638 | 1 per cable | Measure the cable first |

#### Mains power and distribution

| Part | Buy | Qty | Notes |
|---|---|---|---|
| **RCBO**, 2-pole, 16 A, 30 mA, **type A** | [ABB DS201 M B16 A30](https://ie.rs-online.com/web/p/rcbos/2016959), RS 201-6959 | 1 | Fault current and overload in one unit |
| The same for IT/TT supplies | [ABB DS202C B16 A30](https://ie.rs-online.com/web/p/rcbos/7673810), RS 767-3810 | instead of the one above | Two protected poles: have the electrician confirm. Discontinued at RS in Norway. [Elektrika][ds202] in Latvia lists it. Schneider A9D37216 is an alternative: see [Norway](#norway-parts-from-elektroimportøren) |
| **Power distribution block**, 4 bars, 100 A | [Schneider LGY410028](https://ie.rs-online.com/web/p/distribution-blocks/2118763), RS 211-8763 | 1 | 7 connections on each bar. See [how to use the bars](#how-to-use-the-distribution-block) |
| **Earth terminals** | [Phoenix Contact UT 2,5-PE](https://ie.rs-online.com/web/p/din-rail-terminal-blocks/6273743), RS 627-3743 | 1 per earth wire pair | Join through the DIN rail, which must be earthed. Up to 4 mm² |
| Terminals for the 24 V side | [Phoenix Contact UT 2,5](https://ie.rs-online.com/web/p/din-rail-terminal-blocks/6273737), RS 627-3737 | about 10 | Up to 4 mm² |
| End covers and end stops | [D-UT 2,5/10](https://ie.rs-online.com/web/p/din-rail-terminal-accessories/6273973), RS 627-3973 and [E/NS 35 N](https://ie.rs-online.com/web/p/din-rail-terminal-accessories/8039481), RS 803-9481 | as needed | Close the last terminal in a row and stop the row from sliding |
| Mains plug, blue CEE, 16 A | [ABB 216EP6](https://ie.rs-online.com/web/p/industrial-power-connectors/1358536), RS 135-8536 | 1 | 230 V, 2P+E, IP44. The electrician fits a matching wall socket |
| Matching cable socket | [ABB 216EC6](https://ie.rs-online.com/web/p/industrial-power-connectors/1358538), RS 135-8538 | optional | Only for an extension |
| Supply cable, 3 × 2.5 mm² with earth | [Lapp H07RN-F by the metre][conrad] (Conrad), or [50 m reel](https://ie.rs-online.com/web/p/power-cable/8179006), RS 817-9006 | as needed |  |
| Wire inside the box, 2.5 mm² | TME (PL), Lapp H07V-K: [brown][tmebr], [dark blue][tmebl], [green/yellow][tmepe] | as needed | 100 m reels. The electrician probably has this |
| Wire for the 24 V side, 0.75 mm² | [Lapp H05V-K, dark blue](https://ie.rs-online.com/web/p/hook-up-wire/7244351), RS 724-4351 | as needed | 100 m reel |
| Ferrules, 2.5 mm² | [RS PRO, 100 pcs](https://ie.rs-online.com/web/p/bootlace-ferrules/1787316), RS 178-7316 | 1 pack | For stranded wire in screw terminals |

#### Switching: elements and pumps

| Part | Buy | Qty | Notes |
|---|---|---|---|
| **SSR for the elements** | [Carlo Gavazzi RGC1A60D32KKE](https://ie.rs-online.com/web/p/solid-state-relays/2010830), RS 201-0830 | 1 per element | Zero-cross, [30 A at 40 °C][rgc], built-in heat sink. [A cheaper one](#why-these-switching-parts) has a catch |
| **Relay for the pump** | [Finder 38.51.7.024.0050](https://ie.rs-online.com/web/p/electromechanical-interface-relays/3864419), RS 386-4419 | 1 per pump | Mechanical 6 A relay with 24 V DC coil. Use the normally open contact |
| **Contactor K1**, 2 normally open (NO) contacts, 24 V coil | [Finder 22.32.0.024.4320](https://ie.rs-online.com/web/p/contactors/7892708), RS 789-2708 | 1 | 25 A per pole (AC-1), [3 mm contact gap][f22] |
| **Start relay KA**, 2 changeover contacts, 24 V DC coil | [Finder 48.52.7.024.0050SPA](https://ie.rs-online.com/web/p/electromechanical-interface-relays/6237157), RS 623-7157 | 1 | DIN rail, 8 A contacts. Use the normally open ones |
| **Emergency stop** | [Schneider XB4BS8442](https://ie.rs-online.com/web/p/emergency-stop-push-buttons/7951306), RS 795-1306 | 1 | 1 NC contact, twist to release |
| Start button | [Schneider XB4BA31](https://ie.rs-online.com/web/p/push-button-complete-units/3308638), RS 330-8638 | 1 | Green, spring return, 1 NO contact |
| **Thermal cut-out**, 120 °C, manual reset | [RS PRO bimetal, NC](https://ie.rs-online.com/web/p/thermostatic-switches/2228261), RS 222-8261 | 1, unless you reuse the stock one | 16 A at 250 V. 120 °C is a starting point: see [Safety chain](#safety-chain-24-v-dc) |

#### Control electronics

| Part | Buy | Qty | Notes |
|---|---|---|---|
| **Raspberry Pi** | [Pi 5, 4 GB][kiwipi5] or [Pi 4, 4 GB][kiwipi4] (Kiwi Electronics) | 1 | Either works |
| **Supply for the Pi**, EU plug | Pi 5: [Raspberry Pi 27 W](https://ie.rs-online.com/web/p/raspberry-pi-power-supplies/0219261), RS 219-261. Pi 4: [Raspberry Pi 15 W][kiwipsu] (Kiwi Electronics) | 1 | Goes in the socket below |
| Socket for the Pi supply, Schuko, for DIN rail | [ABB M1175](https://ie.rs-online.com/web/p/non-fused-din-rail-terminals/8294559), RS 829-4559 | 1 | Connect it before K1, so the Pi stays on. Checked on the Swedish shop, not the Irish one |
| **24 V DC supply** | [Mean Well HDR-15-24](https://ie.rs-online.com/web/p/din-rail-power-supplies/1457862), RS 145-7862 | 1 | 0.63 A, DIN rail. Runs K1, the SSR inputs and the pump relays |
| Driver chip | [ST ULN2803A](https://ie.rs-online.com/web/p/darlington-pairs/1686833), RS 168-6833 | 1 | 8 channels, 50 V. [2.4 V on the input][uln] is enough for 200 mA, and we need far less |
| Board for the driver chip | [Prototyping HAT][berryhat] (BerryBase, DE) | 1 | Solder the chip here. Keep 24 V tracks well away from the Pi's pins. **Not confirmed** that it fits inside the Pi housings above |

#### How to use the distribution block

Its four bars are separate, so one block does the whole box. **Label the bars**: two of them stay live
when K1 is open.

| Bar | Fed from | Goes to |
|---|---|---|
| 1: L, always on | RCBO | K1, 24 V supply, Pi socket |
| 2: N or second phase, always on | RCBO | K1, 24 V supply, Pi socket |
| 3: L, after K1 | K1 | Each SSR, each pump relay |
| 4: N or second phase, after K1 | K1 | Each element, each pump |

Never use the block for earth. Earth wires go to the earth terminals. The electrician must check that
the wires suit the holes, since the larger ones are made for thicker wire.

### Parts that depend on the machine

| Machine | SSRs | Pump relays | Sensor | Also |
|---|---|---|---|---|
| BrewZilla 35 L Gen 3.1.1 | 2 | 1 | DS18B20 | Element cable |
| Braumeister 50 L, two pumps | 2 (1 if there is one heater plug) | 2 | PT1000 board | [Hirschmann sockets](#plug-in-connection-on-the-braumeister) |
| Braumeister PLUS 50 L, one pump | 2 (1 if there is one coil or heater plug) | 1 | PT1000 board | [Hirschmann sockets](#plug-in-connection-on-the-braumeister), if it has plugs |
| Braumeister 20 L | 1 | 1 | PT1000 board | [Hirschmann sockets](#plug-in-connection-on-the-braumeister) |
| Beer Brew 30 and 60 | 2 | 1 (none without a pump) | DS18B20 | Element cable |

| Part | Buy | Qty | Notes |
|---|---|---|---|
| PT1000 board (Braumeister) | [Adafruit 3648][dk3648] (DigiKey, Norwegian shop) or [BerryBase][berry] (DE) | 1 | MAX31865 with 4300 Ω. **Not Adafruit 3328** (RS 288-1850): that is the PT100 version. In stock at DigiKey, but not at BerryBase, when we checked |
| DS18B20 probe (BrewZilla, Beer Brew) | [Adafruit 642][dk642] (DigiKey) or [Kiwi Electronics][kiwiprobe] | 1 | Heat-resistant PTFE cable. Use it in a thermowell. In stock at DigiKey, but not at Kiwi, when we checked |
| Cheaper DS18B20 probe | [DFRobot DFR0198](https://ie.rs-online.com/web/p/sensor-development-tools/2049893), RS 204-9893 | instead of the one above | Its PVC cable should stay below 100 °C, so don't use it where the cable can touch a boiling kettle |
| ADC board, only for a stock NTC sensor | [DFRobot DFR0553](https://ie.rs-online.com/web/p/analogue-development-tools/2163761), RS 216-3761 | 1 | ADS1115. Power it from 3.3 V, see [sensors.md](sensors.md#ntc-thermistor-wiring-ads1115) |
| Element cable, 3 × 2.5 mm² with earth, 180 °C (BrewZilla, Beer Brew) | [Lapp ÖLFLEX HEAT 180 SiHF 3G2.5][tme] (TME), or [50 m reel](https://ie.rs-online.com/web/p/power-cable/7142325), RS 714-2325 | as needed | Silicone, for the hot area under the kettle. It is soft, so protect it from sharp edges |

### Norway: parts from Elektroimportøren

[Elektroimportøren](https://www.elektroimportoren.no/) sells most of the electrical parts for the control box. The number after each
link is its article number. We checked each product page in December 2026, but **stock changes**.

> The shop states that equipment meant for a fixed electrical installation may only be installed by a
> registered electrical company. Let your electrician approve the list, or order it for you.

| Part | Buy | Qty | Notes |
|---|---|---|---|
| **RCBO**, 2-pole, 16 A, 30 mA, type A | [Schneider iC60 RCBO, B curve](https://www.elektroimportoren.no/schneider-jordfeilautomat-ic60-2p-16a-30ma-b-10ka/1600903/Product.html), 1600903 | 1 | Schneider A9D37216. [Both poles are protected][a9d], which IT and TT supplies need |
| **Power distribution** | [Cenika distribution terminal 2x25-2x16, grey](https://www.elektroimportoren.no/distribusjonsklemme-al-cu-2x25-2x16-graa/1201215/Product.html), 1201215 | 4 (6 with two pumps) | 4 connections each. Replaces the distribution block: see below |
| **Pump relay**, 24 V DC | [RTK 424024L with socket](https://www.elektroimportoren.no/komplett-rele-med-sokkel-24vdc-8a-rtk-424024l/4386484/Product.html), 4386484 | 1 per pump | 8 A, changeover contacts. Use the normally open pair |
| **Start relay KA** | The same RTK 424024L, 4386484 | 1 | [Two changeover contacts][rtk]. Use both normally open pairs |
| **Emergency stop** | [ABB CE4T-10R-02](https://www.elektroimportoren.no/noedstopp-roed-40mm-vri-retur-ce4t-10r-02/4372717/Product.html), 4372717 | 1 | 2 NC contacts, twist to release. Use one of them |
| Start button | [ABB CP1-10G-11, green](https://www.elektroimportoren.no/trykknapp-impuls-groenn-cp1-10g11-komplett-abb/4372678/Product.html), 4372678 | 1 | 1 NO and 1 NC contact. Use the NO one |
| Socket for the Pi supply, for DIN rail | [Cenika Schuko, single](https://www.elektroimportoren.no/schukostikk-dinmontert-enkel/1615673/Product.html), 1615673 | 1 | Connect it before K1 |
| **DIN rail**, 35 mm | [EFA TS 35, 2 m](https://www.elektroimportoren.no/din-montasjeskinne-ts-35-hullet-2m/1272751/Product.html), 1272751 | 1 | Cut to length |
| Terminals for the 24 V side | [EFA WK 2,5/U](https://www.elektroimportoren.no/rekkeklemme-wk-2-5-u-vo/1264600/Product.html), 1264600 | about 10 | 2.5 mm² |
| **Earth terminals** | [EFA WK 4 SL/U](https://www.elektroimportoren.no/wk-4-sl-u-jordklemme-vo/1264642/Product.html), 1264642 | 1 per earth wire pair | 4 mm². The shop is selling off the last ones. If it's gone, use [WK 6 SL/U](https://www.elektroimportoren.no/wk-6-sl-u-jordklemme-vo/1264643/Product.html), 1264643 |
| End plates and end stops | [AP 2,5-4](https://www.elektroimportoren.no/ap-2-5-4-endeplate-vo/1264611/Product.html), 1264611, and [9708/2S35](https://www.elektroimportoren.no/endestopper-9708-2s35/1264672/Product.html), 1264672 | as needed | The end plate fits the WK terminals |
| Cable gland M20, 6–12 mm | [Schlemmer-Tec M20](https://www.elektroimportoren.no/nippel-m20-schlemmer-tec-6-12-lys-graa/1254712/Product.html), 1254712 | 1 per cable | IP68. Check whether you need a locknut too |
| Cable gland M25, 9–18 mm | [Schlemmer-Tec M25](https://www.elektroimportoren.no/nippel-m25-schlemmer-tec-9-18-lys-graa/1254718/Product.html), 1254718 | for thicker cable | Measure the cable first |
| Supply cable, 3 × 2.5 mm² with earth | [Namron H07RN-F 3G2,5, 10 m](https://www.elektroimportoren.no/namron-gummikabel-h07rn-f-3g2-5-bunt-10-m/59335/Product.html), 59335 | 1 |  |
| Mains plug, blue CEE, 16 A | [Namron 216-6](https://www.elektroimportoren.no/namron-stoepsel-16a-2p-j-230v-6h-ip44-216-6/1504900/Product.html), 1504900 | 1 | 230 V, 2P+E, IP44 |
| Matching wall socket | [Namron 216-6, surface mounted](https://www.elektroimportoren.no/namron-stikkontakt-utvendig-16a-2pol-j-230v-6h-ip44-216-6/1504904/Product.html), 1504904 | 1 | The electrician must fit it |
| Wire inside the box, 2.5 mm² | [Namron RK, brown](https://www.elektroimportoren.no/namron-rk-750v-2-5-brun-snelle/1040525/Product.html), 1040525; [blue](https://www.elektroimportoren.no/namron-rk-750v-2-5-blaa-snelle/1040519/Product.html), 1040519; [green/yellow](https://www.elektroimportoren.no/namron-rk-750v-2-5-gul-groenn-snelle/1040527/Product.html), 1040527 | as needed | 100 m reels. The electrician probably has this |
| Wire for the 24 V side, 0.75 mm² | [RK 0,75, blue](https://www.elektroimportoren.no/rk-500v-0-75-blaa-r-100-/1056768/Product.html), 1056768 | as needed | 100 m |
| Ferrules | [2.5 mm²](https://www.elektroimportoren.no/isolert-endehylse-2-5mm2-8-blaa/2042947/Product.html), 2042947; [0.75 mm²](https://www.elektroimportoren.no/isolert-endehylse-0-75mm2-8-hvit/2042937/Product.html), 2042937 | 1 pack of each | Packs of 100 |

**Using the distribution terminals.** Fit one for each bar in
[the distribution block table](#how-to-use-the-distribution-block), and label them the same way. With
two pumps, add a second terminal to bar 3 and one to bar 4, each joined to the first with a 2.5 mm²
wire. Use ferrules on stranded wire.

#### What to buy elsewhere

We didn't find a suitable version of these at Elektroimportøren. Use the links in
[the main list](#the-control-box-same-for-every-machine), or search for the RS number at
`no.rs-online.com`:

| Part | RS no. | Why not from Elektroimportøren |
|---|---|---|
| **SSR for the elements** | 201-0830 | No SSRs found in the shop |
| **Contactor K1** | 789-2708 | Its 25 A ABB contactor with a 24 V coil ([ESB25-22N-01](https://www.elektroimportoren.no/modulaer-kontaktor-esb25-22n-01-24v-ac-dc-abb/4190257/Product.html)) cost far more than the Finder at RS when we checked, and was in no store |
| **Thermal cut-out**, 120 °C, manual reset | 222-8261 | None found |
| 24 V DC supply | 145-7862 | It has [one for DIN rail](https://www.elektroimportoren.no/dc-stroemforsyning-liker-60w-90-265-24-vdc-smps/6644288/Product.html), 60 W, which is far larger and more expensive than needed |
| Control box, steel | 775-5808 | Its plastic boxes are shallower, and plastic holds on to the heat from the SSRs |
| Pi, its supply and housing, driver chip and board | see the main list | Not sold there |
| PT1000 board (Braumeister) | – | Not sold there. [DigiKey][dk3648] shows prices in kroner |
| Hirschmann and Binder connectors (Braumeister) | see [the table](#plug-in-connection-on-the-braumeister) | We didn't find the right types there. TME has the Hirschmann ones |

For a BrewZilla or Beer Brew, the shop has a DS18B20 probe with a
[1 m](https://www.elektroimportoren.no/temperature-sensor-ds18b20-1-meter/5400898/Product.html) or
[3 m](https://www.elektroimportoren.no/shelly-temperature-sensor-ds18b20-3-meter/5400899/Product.html)
cable (Shelly, 5400898 and 5400899). The probe is rated to 125 °C, but the shop doesn't say what the
cable can take. Use it in a thermowell and keep the cable away from the hot kettle, or buy the
heat-resistant Adafruit 642 instead.

### Why these switching parts

**Why the 30 A SSR and not a cheaper 25 A one?** Both carry the load. But in a short circuit, the
breaker has to trip before the SSR is destroyed. Carlo Gavazzi's [coordination table][rgc] pairs the
RGC..32 with an ABB S201-B16 breaker (2.5 mm² wire, at least 3 m from breaker to load and back). For
the RGC..25, the largest B-curve breaker listed is 13 A. The table covers those MCBs, not the RCBO
above, so the electrician should confirm the final pair.

**A cheaper SSR, with a catch.** The [celduc SUL942460][sul] (RS 917-4844) has the heat sink built in,
fits a DIN rail, switches at zero crossing and takes 3.5–32 V DC. It was clearly cheaper than the
RGC1A60D32KKE when we checked. It carries [20 A at 40 °C][sulds], and no single element in this guide
except a one-coil 3200 W Braumeister uses more than 8.7 A.

The catch is short circuits. Its I²t rating is only 340–600 A²s, and [its datasheet][sulds] says a relay
needs more than 5000 A²s to be protected by a circuit breaker. The RCBO alone will therefore not save
it: a short circuit can destroy it, and it may then stay switched on. The datasheet names a fast
semiconductor fuse (Ferraz gRC 25 A, 14 × 51 mm) for each relay. Use this SSR only if the electrician
approves it and decides on the fuse. After any short circuit or RCBO trip, test that every SSR still
switches off before you brew. K1, the thermal cut-out and the emergency stop are needed as before.

**Why a mechanical relay for the pump?** The pumps use 6–27 W, only 0.03–0.12 A. The SSR above needs
[at least 0.5 A][rgc] to work properly, and leaks a little when off.

**Avoid** unbranded "SSR-25 DA" and "SSR-40 DA" modules, whose real ratings are unknown, and hobby
relay boards for the elements. Many of those boards also switch on when the pin is low.

### Enclosure

A 400 × 300 × 200 mm steel box, such as the
[RS PRO IP66 wall box](https://ie.rs-online.com/web/p/wall-boxes/7755808) (775-5808), is a reasonable
starting size. Check with the electrician that everything fits with room for cooling.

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
| 4, 3 | Thermal cut-out | **Safety chain**, in series with the emergency stop |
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

### Plug-in connection on the Braumeister

This applies to every Braumeister in this guide.

**Leave Speidel's cables and plugs as they are.** Put matching sockets on the BurPi box, wired to the
SSRs and pump relays inside. The machine then plugs into BurPi the way it plugs into the original
controller, and you can go back by moving the plugs.

| Machine's plug | Socket on the BurPi box | RS stock no. | Wired to |
|---|---|---|---|
| Heater | [Hirschmann STAKAP 200](https://ie.rs-online.com/web/p/industrial-power-connectors/1559480) (932 045-106) | 155-9480 | SSR output, the other supply conductor from K1, earth |
| Pump, one socket each | [Hirschmann STAKAP 2](https://ie.rs-online.com/web/p/industrial-power-connectors/1902392) (930 329-106) | 190-2392 | Pump relay's normally open contact, the other supply conductor from K1, earth |
| Sensor | [Binder 99-0406-00-03](https://ie.rs-online.com/web/p/industrial-circular-connectors/1902450), a cable connector | 190-2450 | MAX31865 board |
| – | [Hirschmann STASI 2](https://ie.rs-online.com/web/p/mains-connector-accessories/1685653) locking clip, one per mains socket | 168-5653 | Holds the plug in place |

[TME](https://www.tme.eu/en/katalog/st-connectors_112984/p,hirschmann_157/) in Poland also has the
Hirschmann parts, in stock when we checked:
[STAKAP 200][tme200], [STAKAP 2][tme2] and [STASI 2][tmestasi] (at least 2 clips per order).

**Check your plugs before you order.** The types come from a [conversion of a 2015 20 L
machine][cbpi], which used the cable versions
[STAK 200](https://ie.rs-online.com/web/p/industrial-power-connectors/1559474) and
[STAK 2](https://ie.rs-online.com/web/p/industrial-power-connectors/1685593). We chose the panel
versions because they need no loose cable, and the cable versions only accept thin cable (up to
6.5 mm outside). The type is **not confirmed** for the 50 L, and newer
machines may have something else. If so, look for the maker's name and part number on the plug and
buy its counterpart. If the cable has no plug, ask the electrician to fit a 16 A pair.

- **The live side must be the socket.** All these mains parts are sockets, so no live pins are exposed
  when the machine is unplugged. Never put a plug with pins on the BurPi side.
- **Lead inside the box.** The socket terminals take at most 1.5 mm². Run 2.5 mm² up to the SSR and
  terminal blocks, then a short, heat-resistant 1.5 mm² lead to the socket. The electrician must
  confirm that the RCBO and SSR are suitable for that lead.
- **Keep them dry.** The STAKAP 200 is only [IP20][stakap], with no protection against water, even in
  an IP66 box. Place the box where steam, splashes and spills can't reach the sockets, or have the
  electrician add a cover.
- **Pins.** Before wiring a socket, the electrician must measure which pins go to the element, the
  pump and earth on your machine. Don't assume that the write-up matches it.
- **Don't mix them up.** The pump socket has no coding, so the heater plug may fit in it. That would
  put up to 13.9 A through a 6 A pump relay. Label every plug and socket clearly.
- **Never plug or unplug under load.** The connectors [aren't made for it][stakap]. Press the
  emergency stop and unplug the box from the wall first. Lock every plug with its clip.
- **One heater plug means one SSR.** If a single plug feeds both coils of a 50 L, BurPi can't switch
  them separately. Leave out SSR 2, remove `heater_2` from the profile and set `heater_1` to the
  total power. With two heater plugs, use two sockets and two SSRs.
- **Earth.** The same write-up found an earth connection only in the pump plug. If yours is the same,
  run a separate earth wire from the box to a bolt on the kettle, chosen by the electrician. That
  leaves the original cable untouched. It must be fitted whenever BurPi is connected.
- **Thermal cut-out.** If you fit one to the kettle, give its two wires their own small low-voltage
  connector.

#### Going back to the original controller

Keep the original controller unmodified, somewhere dry.

1. Press the emergency stop, unplug the BurPi box from the wall and let the kettle cool.
2. Move the heater, pump and sensor plugs to the original controller, and lock them.
3. Leave the added earth wire and thermal cut-out on the kettle. The original controller doesn't use
   that cut-out, so it gives no protection there.
4. Test with water before you brew. Do the same when you change back to BurPi.

Ask the electrician to confirm that you may do this swap yourself.

#### Is the original cable thick enough?

The original cables can be used for the load they were made for. BurPi doesn't raise that current. We
haven't confirmed their size: look for it on the cable. The electrician must check that cable and
plug are undamaged and don't get hot at full power. A 2.5 mm² cable would have more margin, but it
doesn't fit these connectors, so changing it means giving up the easy way back.

Speidel designed the cable for the original machine, which is a good reason to trust it at its
original load. The machine's CE marking does not cover the converted machine, so it doesn't replace
the electrician's check.

| What the cable carries | At 230 V | At 253 V |
|---|---|---|
| One 1300 W coil | 5.7 A | 6.2 A |
| One 1600 W coil | 7.0 A | 7.7 A |
| One 2000 W coil | 8.7 A | 9.6 A |
| Both coils of a 50 L, 3200 W | 13.9 A | 15.3 A |

For comparison, one datasheet rates 1.5 mm² cable at [16 A in free air][cable], and the connectors
are rated 16 A. If one cable and plug carry both coils, the margin is small: check them for heat
after the first hour at full power, and regularly after that.

### Wiring and parts

| | | Source |
|---|---|---|
| Elements | 2 heating coils, 3200 W in total | [2017 manual][bm2017] |
| Pumps | 2 × 9 W (2 × 23 W on [early machines][bm2007]) | [2017 manual][bm2017] |
| Sensor | PT1000, 2-wire | [CraftBeerPi example][cbpi] (on a 20 L) |
| Thermal cut-out | **Not confirmed**: look for one, fit one if missing | |
| Profile | [`braumeister-plus-50.toml`](../config/braumeister-plus-50.toml) | |

Parts: 2 SSRs (one if there is a single heater plug), 2 pump relays, 1 MAX31865 board (PT1000
version), and the [matching sockets](#plug-in-connection-on-the-braumeister).

- **Connectors and earth.** See [plug-in connection](#plug-in-connection-on-the-braumeister). The
  connector types and the number of heater plugs are **not confirmed** for the 50 L.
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

Parts: 2 SSRs (one if there is a single coil or heater plug), 1 pump relay, 1 MAX31865 board (PT1000
version), and the [matching sockets](#plug-in-connection-on-the-braumeister) if your machine has
plugs.

- **Pump speed** is set with a [knob on the pump][bmde]. BurPi only switches the pump on and off, so
  leave the knob at Speidel's mark. Don't use an SSR or a dimmer to control the speed.
- **Pump wiring.** Speidel's [controller replacement sheet][ctl1] shows a pump with L, N and earth
  terminals, which suggests a 230 V pump. Confirm it on the label.
- **Single coil or heater plug:** leave out SSR 2, remove `heater_2` from the profile and set `heater_1` to 3200 W.
  One RGC1A60D32KKE can carry the 13.9 A. See
  [the original cable](#is-the-original-cable-thick-enough).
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
Add the [matching sockets](#plug-in-connection-on-the-braumeister).

- **Connectors and earth.** This is the size used in the [CraftBeerPi conversion][cbpi] (a 2015
  machine). See [plug-in connection](#plug-in-connection-on-the-braumeister).
- **Pump.** That conversion switches the pump with an SSR. This guide uses a relay with a normally
  open contact instead. If the pump has a speed knob, leave it at Speidel's mark.
- Speidel asks for [at least a 10 A fuse][bm2017] with an RCD for this size. 16 A is fine with
  2.5 mm² cable. The original heater cable can be used: see
  [the original cable](#is-the-original-cable-thick-enough).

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
5. K1 stays off until Start is pressed **and** BurPi heats or runs a pump. Start alone doesn't close
   it, and neither does BurPi alone. It opens a few seconds after BurPi stops, and nothing comes back
   by itself after a power cut.
6. With K1 closed, the emergency stop opens it. So does disconnecting one wire of the thermal cut-out,
   and unplugging the Pi's supply.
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
[stakap]: https://www.belden.com/products/connectors/industrial-connectors/power-connectors/stakap-200
[wd]: https://dri.es/node/5771
[ds202]: https://www.elektrika.lv/en/automatics-and-control/breakers-and-din-modular-devices/leakage-protection/abb-2p-b16-30ma-residual-current-breaker-with-2csr252140r1165
[conrad]: https://www.conrad.com/en/p/lapp-1600118-1-rubber-flexible-cable-h07rn-f-3-g-2-5-mm-3-g-2-5-mm-black-sold-per-metre-600562.html
[tme]: https://www.tme.eu/en/details/heat180sihf-3g2.5/silicone-cables-multicore/lapp/0046020/
[kiwipsu]: https://www.kiwi-electronics.com/en/brand-raspberry-pi/raspberry-pi-4-usb-c-power-supply-black-eu-4270
[kiwiprobe]: https://www.kiwi-electronics.com/en/high-temp-waterproof-ds18b20-digital-temperature-sensor-plus-resistor-1431
[a9d]: https://www.elektroimportoren.no/docs/lib/1600903-Produktblad-3.pdf
[k1no]: https://no.rs-online.com/web/p/contactors/7892708
[rtk]: https://www.onninen.no/en/gylling-rtk-424024l-komp-rele-m-sokkel-24vdc-8a/p/GDG935
[sul]: https://www.tme.eu/en/details/sul942460/one-phase-solid-state-relays/celduc/
[sulds]: https://docs.rs-online.com/5fed/0900766b814a8e16.pdf
[berryhat]: https://www.berrybase.de/en/prototyping-hat-for-raspberry-pi
[kiwi5case]: https://www.kiwi-electronics.com/en/din-rail-enclosure-for-rpi-5-19936
[kiwipi5]: https://www.kiwi-electronics.com/en/raspberry-pi-5-4gb-11579
[kiwipi4]: https://www.kiwi-electronics.com/en/raspberry-pi-4-model-b-4gb-4268
[tmebr]: https://www.tme.eu/en/details/h07v-k1x2.5br/single-core-cable-strand/lapp/4520032/
[tmebl]: https://www.tme.eu/en/details/h07v-k1x2.5dbl/single-core-cable-strand/lapp/4520142/
[tmepe]: https://www.tme.eu/en/details/h07v-k1x2.5gryl/single-core-cable-strand/lapp/4520002/
[dk3648]: https://www.digikey.no/en/products/detail/adafruit-industries-llc/3648/7807995
[dk642]: https://www.digikey.com/en/products/detail/adafruit-industries-llc/642/7244935
[tme200]: https://www.tme.eu/at/details/stakap200/st-steckverbinder/hirschmann/932045106-stakap-200/
[tme2]: https://www.tme.eu/gb/details/stakap2/st-connectors/hirschmann/930329106-stakap-2/
[tmestasi]: https://www.tme.eu/en/details/stasi-2/st-connectors/hirschmann/732044000-stasi-2/
[berry]: https://www.berrybase.de/adafruit-pt1000-rtd-temperatursensor-verstaerker-max31865
[omron]: https://www.ia.omron.com/product/cautions/18/safety_precautions.html
[rgc]: https://www.gavazziautomation.com/fileadmin/images/PIM/DATASHEET/ENG/rgc.pdf
[f22]: https://cdn.findernet.com/app/uploads/T2232_34TEN.pdf
[uln]: https://www.onsemi.com/download/data-sheet/pdf/uln2803-d.pdf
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
