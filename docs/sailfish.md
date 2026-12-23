# Sailfish OS app

The BurPi app for Sailfish OS does the same as the [Android app](android.md): it finds BurPi on your
network, shows the same screens as the touch display, and sends a notification when it's time to
add hops, when a step needs you, or when a safety fault locks the heaters.

> 🧪 This is a test version. It works on the Jolla Phone (2026); other phones are untested. Please
> [report](https://github.com/demo081286/BurPi/issues) what you find.

## Install

Sailfish OS 5.0 or newer is needed. The app isn't in the Jolla Store yet, so install the package:

1. On the phone, open **Settings > System > Untrusted software** and allow it.
2. Open the [releases](https://github.com/demo081286/BurPi/releases) and download the package for
   your phone from **Assets**. Try `aarch64` (64-bit) first. If the phone refuses it, it has a 32-bit
   Sailfish OS: take `armv7hl`. (`i486` is for the emulator.)
3. Open **Settings > Transfers**, tap the downloaded file and choose **Install**.
4. Open BurPi and accept the permissions.

To update, install the package from a newer release on top.

## Using it

The phone must be on the same network as BurPi. The app asks every address in the phone's own subnet
(for example 192.168.1.1–254) on port 8080. If BurPi uses another port, or is on another subnet, type
the address, which is shown on BurPi's screen under Settings › Network.

- The app remembers the BurPi you used and opens it straight away next time. Swipe back from the
  left edge for the list.
- The cover on the home screen shows the temperature, the target and the current step.
- **While BurPi heats** (a brew, manual mode or autotune) the app keeps the screen on, and in the
  background it keeps the phone awake enough to ask BurPi for news every five seconds. Keep the app
  open: closing it stops the alerts.
- Brew logs are saved in the phone's Downloads folder.
- Links to other sites open in the browser. Only BurPi's own address, or its new address after you
  change its IP in Settings › Network, is shown inside the app.

## How it works

The app ([`sailfish/`](../sailfish)) is a small Silica shell around BurPi's web UI, which it loads
from the Pi. It differs from the Android app in three ways:

- **Alerts:** Sailfish pauses web pages in the background, so the app reads `GET /api/state` itself
  (`qml/Monitor.qml`) instead of relying on the page.
- **Finding BurPi:** apps in the Jolla Store can't use avahi (mDNS), so there is only the scan.
- **Web engine:** Sailfish OS 5.0 has the engine of Firefox 91. Keep that in mind in `web/`: check
  newer CSS and JavaScript features at [caniuse.com](https://caniuse.com) and add a fallback.

The alert texts in `qml/js/alerts.js` are copied from the web UI's translations. After changing them
there, run `python3 tools/sailfish_strings.py`.

## Building

You need Docker. The first run downloads the Sailfish SDK image (about 5 GB).

```bash
sailfish/build.sh            # sailfish/RPMS/harbour-burpi-*.rpm, for all phone types
sailfish/build.sh aarch64    # just one
```

The script also runs the Jolla Store's
[own check](https://github.com/sailfishos/sdk-harbour-rpmvalidator). It passes with one warning about
`GLIBC_2.34`, because the app is built for Sailfish OS 5.0 so that it runs there too.

The Sailfish workflow does the same for pull requests that touch `sailfish/`, and attaches the
packages to every release. The package version comes from `__version__`, but the store only takes
three numbers that always go up, so the last one also holds the beta: 0.4.0-beta.11 becomes 0.4.11,
0.4.0 becomes 0.4.99, and 0.4.1-beta.1 becomes 0.4.101.

## Jolla Store (maintainers)

The store takes a new app after a manual review. In November 2026 people
[reported a wait of about six weeks](https://forum.sailfishos.org/t/just-asking-how-long-app-review-queue-is/30814).

1. Test the package on a real phone first: search, a brew in the simulator, an alert with the app
   in the background, a brew log download and a BeerXML import.
2. Sign in at [harbour.jolla.com](https://harbour.jolla.com) with a Jolla account and accept the
   [developer terms](https://harbour.jolla.com/terms).
3. Add an app of the type Sailfish OS, and upload the packages for `aarch64`, `armv7hl` and `i486`.
   Upload a stable release: every version number must be higher than the last one.
4. Fill in the listing:

| Field | Value |
|---|---|
| Title | BurPi |
| Summary | [short_description.txt](../fastlane/metadata/android/en-US/short_description.txt) |
| Description | [full_description.txt](../fastlane/metadata/android/en-US/full_description.txt) |
| Icon | `sailfish/icons/172x172/harbour-burpi.png` |
| Screenshots | From the phone, taken in the simulator |
| Website and source code | `https://github.com/demo081286/BurPi` |
| Privacy policy | `https://github.com/demo081286/BurPi/blob/main/docs/privacy.md` |
| Price | Free |

5. Write this in the message to the reviewers:

> The app is a remote control for BurPi, an open source brewing controller on the user's own
> network. To try it without the hardware, run the simulator on a computer on the same WiFi as
> the phone (Python 3.11 or newer): `git clone https://github.com/demo081286/BurPi && cd BurPi &&
> python3 -m burpi --sim --speed 30`. Open the app and pick the BurPi it finds, or type the
> computer's address.

See also the store's [FAQ](https://harbour.jolla.com/faq) and the
[allowed APIs](https://docs.sailfishos.org/Develop/Apps/Harbour/Allowed_APIs/).
