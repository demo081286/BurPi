# Installing on a Raspberry Pi

Tested target: Raspberry Pi OS (Bookworm or newer) with desktop, Python 3.11+.

## 1. Install the service

```bash
git clone https://github.com/<you>/burpi && cd burpi
sudo ./deploy/install.sh config/braumeister-plus-50.toml
```

This installs the packages BurPi needs (`python3-gpiozero`, `python3-spidev`), enables SPI and
1-wire, copies BurPi to `/opt/burpi`, puts your profile in `/etc/burpi/config.toml` and starts the
`burpi` systemd service. Open `http://<pi-address>:8080` from any device on the network.

Useful commands:

```bash
journalctl -u burpi -f              # live log
sudo systemctl restart burpi        # after editing /etc/burpi/config.toml
sudo systemctl stop burpi           # everything off
```

**First run with hardware:** start without water in the kettle *and with the elements
disconnected*, open the Manual screen and check that each pump tile switches the right pump and
that the temperature looks right. Then reconnect the elements, fill with water and run the
"Rask test (vann)" recipe.

## 2. Kiosk mode (full-screen touch UI)

`/opt/burpi/kiosk.sh` waits for BurPi to answer and starts Chromium full screen. Add it to the
desktop session's autostart.

On recent Raspberry Pi OS (labwc desktop):

```bash
mkdir -p ~/.config/labwc
echo "/opt/burpi/kiosk.sh &" >> ~/.config/labwc/autostart
```

On older Bookworm images with the Wayfire desktop, add this to `~/.config/wayfire.ini` instead:

```ini
[autostart]
burpi = /opt/burpi/kiosk.sh
```

Also worth doing in `sudo raspi-config`: enable desktop auto-login and turn off screen blanking.
Reboot, and the Pi starts straight into BurPi.

To leave kiosk mode, plug in a keyboard and press `Alt+F4`.

## 3. Updating

```bash
cd burpi && git pull
sudo ./deploy/install.sh   # keeps your /etc/burpi/config.toml
```
