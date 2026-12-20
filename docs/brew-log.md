# Brew log

BurPi records every brew from start to finish. Open **Log** in the tab bar to see them.

| What | |
|---|---|
| **Temperatures** | Kettle temperature, target, heater power and pumps every 5 seconds, drawn as a chart. |
| **Steps** | When each step started and how long it took. |
| **Events** | Targets reached, steps that waited for you, hop and other additions, pauses, skipped steps, manual control, pumps stopped because the wort was too hot, safety faults and the STOP button. |
| **Result** | *Finished*, *Stopped* (by you), or *Interrupted* (power cut or crash; BurPi closes the log when it starts again). |
| **Measurements and notes** | Mash pH, gravities and volumes, and free-text notes. Add them from the finish screen (**Brew log**) or any time later. |

The last **30** brews are kept on the Pi. When a new brew starts, the oldest ones beyond that are
deleted. Keep more by adding this to the machine profile (`/etc/burpi/config.toml`):

```toml
[logging]
keep_brews = 100   # at least 30
```

A brew log is a few hundred kilobytes, so even 500 brews fit easily on the SD card. If the card is
full or read-only, BurPi keeps brewing and only skips the log: logging never stops the heaters.

## Download to a phone or PC

Open BurPi in the browser (or the Android app), go to **Log** and pick a brew:

| Download | Contains |
|---|---|
| **All (ZIP)** | `brew.json`, `samples.csv` and `summary.txt` for the brew |
| **Temperatures (CSV)** | One row every 5 s: `time, minutes, temp_c, target_c, power_pct, pumps, step, phase`. Opens in Excel, LibreOffice Calc or Google Sheets. |
| **JSON** | Everything in one file, for your own scripts |
| **Summary** | A short text report: times, steps, measurements, notes and events |

**Download all** on the Log page gets every brew in one ZIP. The Android app saves downloads to the
phone's *Downloads* folder.

## Copy to a USB stick

Plug a USB stick into the Pi, open **Log** and tap **Copy to USB** (all brews), or **Copy to USB**
inside one brew. BurPi writes one ZIP per brew to `BurPi/brew-logs/` on the stick, then unmounts it.
When it says so, pull the stick out.

Sticks formatted FAT32, exFAT, NTFS or ext4 work. BurPi mounts them through udisks2, which
`install.sh` installs together with a polkit rule (`/etc/polkit-1/rules.d/50-burpi-usb.rules`) that
lets the `burpi` service mount, unmount and power off removable drives. On installs from before the
brew log, run `sudo apt install udisks2` once; the Update button installs the polkit rule.

## Brewfather (BurPi Pro)

With [BurPi Pro](pro.md), a brew of an imported Brewfather batch sends its log to that batch: the
measurements and the new batch status. See [Brewfather](brewfather.md). Logging, downloads and USB
export are free.

## API

| | |
|---|---|
| `GET /api/brews` | all logged brews, newest first, and how many are kept |
| `GET /api/brews/<id>` | one brew: steps, events, measurements, notes and the temperature curve (`points`: `[minutes, temp, target, power%]`) |
| `GET /api/brews/<id>/download?format=zip\|csv\|json\|txt` | download one brew |
| `GET /api/brews/download[?ids=a,b]` | every brew (or some) as one ZIP |
| `POST /api/brews/<id>` | `{"measurements": {"measuredOg": 1.052, …}, "notes": "…", "send": true}` (`send`: also send to Brewfather, Pro) |
| `DELETE /api/brews/<id>` | delete a brew's log (not while it runs) |
| `GET /api/usb` | USB sticks plugged into the Pi |
| `POST /api/brews/usb` | `{"device": "/dev/sda1", "ids": "all"}` copy to the stick and unmount it |
| `POST /api/brews/<id>/brewfather` | send the log to its Brewfather batch now (Pro, else `402`) |
