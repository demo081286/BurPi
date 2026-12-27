# Installing on a Raspberry Pi

Tested target: Raspberry Pi OS (Bookworm or newer) with desktop, Python 3.11+.
To run BurPi in a container instead, see [docker.md](docker.md).

## 1. Install the service

```bash
git clone https://github.com/<you>/burpi && cd burpi
sudo ./deploy/install.sh config/braumeister-plus-50.toml
```

This installs the packages BurPi needs (`python3-gpiozero`, `python3-spidev`), enables SPI,
1-wire and I2C, copies BurPi to `/opt/burpi`, puts your profile in `/etc/burpi/config.toml` and starts the
`burpi` systemd service. Open `http://<pi-address>:8080` from any device on the network.

Useful commands:

```bash
journalctl -u burpi -f              # live log
sudo systemctl restart burpi        # after editing /etc/burpi/config.toml
sudo systemctl stop burpi           # everything off
```

**Nothing wired up yet?** Open Settings › Brewer, choose your machine and **Simulator**, and press
Apply. BurPi then runs without touching the GPIO pins, so there are no sensor faults to clear while
you try it out. Switch to **Hardware** when the box is connected. The same card has
**Add custom brewer** for machines without a built-in profile.

**First run with hardware:** start without water in the kettle *and with the elements
disconnected*, open the Manual screen and check that each pump tile switches the right pump and
that the temperature looks right. Then reconnect the elements, fill with water and run the
"Quick test (water)" recipe.

## 2. Kiosk mode (full-screen touch UI)

On Raspberry Pi OS **with desktop**, `install.sh` sets this up for you: it installs Chromium if it
is missing, adds `/etc/xdg/autostart/burpi-kiosk.desktop`, and switches on desktop auto-login and
off screen blanking (`raspi-config`). Reboot, and the Pi starts straight into BurPi.

`/opt/burpi/kiosk.sh` waits for BurPi to answer and then starts Chromium full screen. It logs to
the journal: `journalctl -t burpi-kiosk`. To leave kiosk mode, plug in a keyboard and press
`Alt+F4`.

Raspberry Pi OS **Lite** has no desktop, so there is no kiosk; use BurPi from a phone or PC, or
install the desktop image. To install without kiosk mode, run
`sudo BURPI_KIOSK=0 ./deploy/install.sh`; that also removes the autostart entry again.

If you added `/opt/burpi/kiosk.sh` to `~/.config/labwc/autostart` or `~/.config/wayfire.ini`
by hand on an older version, you can remove that line. It does no harm either: the script only
starts one browser.

### Boot splash

`install.sh` also installs a Plymouth theme, so the Pi shows the BurPi logo on a dark screen
while it boots instead of scrolling text. It adds `quiet splash plymouth.ignore-serial-consoles
logo.nologo` to `cmdline.txt` (the original is saved as `cmdline.txt.burpi-bak`) and rebuilds the
initramfs if the Pi boots with one. To install without it, run `sudo BURPI_SPLASH=0
./deploy/install.sh`; to add it later, run `sudo ./deploy/install-splash.sh`.

The theme lives in `deploy/plymouth/burpi/`. `logo.png` there is rendered from `logo.svg`, and
`docs/img/` has the logo for light and dark backgrounds.

To go back to the stock splash: `sudo plymouth-set-default-theme -R pix` (or restore
`cmdline.txt.burpi-bak` to show the boot text again).

### Welcome screen

The first time BurPi starts after `deploy/install.sh` (a new install or a reinstall), the touch
screen shows a welcome screen: choose the language, then join a WiFi network (or skip it if the
Pi is on a cable). Both can be changed later under **Settings**. It steps aside while a brew
runs, an element is on or a fault is active, so it never hides those.

### Network and WiFi

The top bar shows the kettle temperature next to the clock (current / set; the current value turns
the set colour once it's reached) and an icon for the link BurPi uses: Ethernet, WiFi with signal
bars, or a struck-through WiFi when there is no network. Tap the icon to open **Settings > Network**.

There you can join a WiFi network straight from the touch screen (it has its own on-screen
keyboard) and choose which link is preferred when both a cable and WiFi are connected. Ethernet is
first by default; BurPi sets this with NetworkManager route metrics, and the other link stays up as
a backup.

Each link has **IP settings**: DHCP (the default, the router hands out the address) or a static
address with subnet, gateway and DNS servers. WiFi needs to be connected first; Ethernet can be set
up before the cable is plugged in. After a change, open BurPi at the new address on phones and PCs
(a page opened at the old address follows it by itself).

This uses NetworkManager (`nmcli`), the default on Raspberry Pi OS Bookworm. `install.sh` and the
updater add a polkit rule (`/etc/polkit-1/rules.d/50-burpi-network.rules`) so the `burpi` service
user may change the network. If you updated to 0.3.0-beta.6 from an older version through the
Update button, the rule arrives with the next update; run `sudo ./deploy/install.sh` to add it
right away. On a fresh Pi, WiFi stays switched off until a WLAN country is set: BurPi switches the
radio on, and if that isn't enough it asks you to set the country in `sudo raspi-config`.

The real network is used whenever NetworkManager is there, also when the brewer runs in simulator
mode. The example networks only appear in the simulator on a machine without NetworkManager (set
`BURPI_NETWORK=sim` to get them anyway, or `off` to hide the Network card's controls).

## 3. Updating

Open **Settings > Software** on the touch screen or any device on your network. Choose a channel:

- **Stable**: tested releases (tags like `v0.2.0`).
- **Beta**: the newest releases, pre-releases included (tags like `v0.3.0-beta.1`).

Press **Check for updates**, then **Update**. BurPi refuses while a brew is running or an element
is on. The update downloads the release from GitHub, checks that it starts with your profile,
switches over and restarts BurPi. If the new version doesn't answer within 60 seconds, BurPi goes
back to the previous version on its own. Follow along with `journalctl -u burpi-update -f`.

After an update, every open screen reloads and shows **What's new**: the release notes of each
release since the version that was last shown, newest first. The list scrolls with a finger on the
touch screen. Press **Got it** to go back to the start screen. The notes come from GitHub, so BurPi
needs internet access to show them.

Each version lives in `/opt/burpi/releases/`, and `/opt/burpi/current` points at the one that
runs. The last three are kept. Your profile in `/etc/burpi/config.toml` and your recipes, logs and
settings in `/var/lib/burpi` are never touched.

### Running an older version

BurPi has no button for going back to an older version. If you need one, download it from the
[releases on GitHub](https://github.com/demo081286/BurPi/releases) or check out its tag with git,
and install it by hand:

```bash
cd burpi && git fetch --tags && git checkout v0.3.0   # the version you want
sudo ./deploy/install.sh   # keeps your /etc/burpi/config.toml
```

Your recipes and settings are kept, but a setting that only the newer version knows about is
ignored by the older one. **Update** under **Settings > Software** brings you back to the newest
release later.

To install from a git checkout instead (for development):

```bash
cd burpi && git pull
sudo ./deploy/install.sh   # keeps your /etc/burpi/config.toml
```

## 4. Making a release (maintainers)

New features and larger changes go out on the Beta channel first.

**Beta** (automatic): set `__version__` in `burpi/__init__.py` to the next beta, for example
`0.3.0-beta.1`, `0.3.0-beta.2`, … in the pull request. When it is merged to `main`, the Release
workflow publishes `v0.3.0-beta.1` as a pre-release by itself.

**Stable** (by hand), once a beta has proven itself:

1. Set `__version__` in `burpi/__init__.py` without a suffix, for example `0.3.0`, and merge that to
   `main`.
2. On GitHub, open **Actions > Release > Run workflow**, keep the branch on `main` and press
   **Run workflow**. (From a terminal, `git tag v0.2.0 && git push origin v0.2.0` does the same.)
3. The workflow runs the tests, builds the Android app, creates the tag and publishes the release
   with `BurPi-vX.Y.Z.apk` attached (signing key: [docs/android.md](android.md#signing-key-maintainers)). App stores: [docs/android-stores.md](android-stores.md). Versions with a `-`
   suffix become pre-releases, which only the Beta channel sees.

After each release, the Docker workflow publishes the container image
([docker.md](docker.md)) as `ghcr.io/demo081286/burpi:<version>`, and moves `beta` or, for a stable
release, both `beta` and `latest` to it. If it failed, run it again: **Actions > Docker > Run workflow**.

### Donations

**Settings > Support BurPi**, the README and GitHub's **Sponsor** button all point to the Ko-fi
page in `DONATE_URL` (`burpi/__init__.py`) and `.github/FUNDING.yml`. The Pi's touch screen can't
open web pages, so there the box shows `web/donate-qr.svg`, a QR code of the same address. If the
address changes, update all three. To make a new QR code (on any computer, not the Pi):

```bash
pip install qrcode
python3 -c "import qrcode, qrcode.image.svg as s; print(qrcode.make('https://ko-fi.com/NAME', image_factory=s.SvgPathFillImage, border=2).to_string(encoding='unicode'))" > web/donate-qr.svg
```

Then add the address as an `<!-- https://ko-fi.com/NAME -->` comment inside the `<svg>` element of the
file; `tests/test_support.py` checks that it matches `DONATE_URL`.
