#!/bin/sh
# Install BurPi on Raspberry Pi OS (Bookworm or newer). Run from the repo folder:
#   sudo ./deploy/install.sh config/braumeister-plus-50.toml
#
# On Raspberry Pi OS with desktop it also sets up kiosk mode: Chromium full screen on the
# display, desktop auto-login and no screen blanking. Skip that with BURPI_KIOSK=0:
#   sudo BURPI_KIOSK=0 ./deploy/install.sh
#
# Layout:  /opt/burpi/releases/<version>/   one folder per installed version
#          /opt/burpi/current -> releases/… the version that runs
# The Update button in Settings adds releases and moves `current` (see burpi/update_apply.py).
set -eu

PROFILE="${1:-config/braumeister-plus-50.toml}"
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
[ -f "$PROFILE" ] || { echo "Profile not found: $PROFILE"; exit 1; }

echo "==> Packages"
apt-get update -qq
apt-get install -y -qq python3 python3-gpiozero python3-spidev python3-lgpio curl avahi-daemon
# udisks2: Brew log > Copy to USB mounts the stick through it (see deploy/burpi-usb.rules).
apt-get install -y -qq udisks2 || echo "Could not install udisks2; copying brew logs to USB won't work"

echo "==> Enable SPI (MAX31865), 1-wire (DS18B20) and I2C (ADS1115 for NTC probes)"
raspi-config nonint do_spi 0 || true
raspi-config nonint do_onewire 0 || true
raspi-config nonint do_i2c 0 || true
# Enabling SPI, 1-wire or I2C only takes effect after a reboot. Starting BurPi before that fails,
# because the sensor it is configured for can't be opened yet.
NEED_REBOOT=""
CFG="$PROFILE"; [ -f /etc/burpi/config.toml ] && CFG=/etc/burpi/config.toml   # the one BurPi will use
if grep -q '"max31865"' "$CFG" && ! ls /dev/spidev* >/dev/null 2>&1; then NEED_REBOOT="SPI"; fi
if grep -q '"ds18b20"' "$CFG" && [ ! -d /sys/bus/w1/devices ]; then NEED_REBOOT="${NEED_REBOOT:+$NEED_REBOOT and }1-wire"; fi
if grep -q '"ntc"' "$CFG" && ! ls /dev/i2c-* >/dev/null 2>&1; then NEED_REBOOT="${NEED_REBOOT:+$NEED_REBOOT and }I2C"; fi

echo "==> Files"
id burpi >/dev/null 2>&1 || useradd --system --no-create-home --groups gpio,spi burpi
# I2C (NTC probes through an ADS1115). Also for installs made before NTC support.
if getent group i2c >/dev/null; then usermod -a -G i2c burpi; fi
mkdir -p /opt/burpi/releases /etc/burpi
# Older installs copied the code straight into /opt/burpi.
rm -rf /opt/burpi/burpi /opt/burpi/web /opt/burpi/recipes /opt/burpi/config
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' burpi/__init__.py)
RELEASE="/opt/burpi/releases/local-v$VERSION-$(date +%Y%m%d%H%M%S)"
mkdir -p "$RELEASE"
cp -r burpi web recipes config deploy "$RELEASE/"
ln -sfn "$RELEASE" /opt/burpi/current.new && mv -T /opt/burpi/current.new /opt/burpi/current
cp deploy/kiosk.sh /opt/burpi/kiosk.sh && chmod +x /opt/burpi/kiosk.sh
[ -f /etc/burpi/config.toml ] || cp "$PROFILE" /etc/burpi/config.toml
# Show the welcome screen (language, then WiFi) on the next start, also after a reinstall.
mkdir -p /var/lib/burpi && touch /var/lib/burpi/first-run
cp deploy/burpi.service deploy/burpi-update.service deploy/burpi-update.path /etc/systemd/system/
# Settings > Network (WiFi setup, Ethernet/WiFi priority) goes through NetworkManager.
if [ -d /etc/polkit-1/rules.d ]; then
  cp deploy/burpi-network.rules /etc/polkit-1/rules.d/50-burpi-network.rules
  cp deploy/burpi-usb.rules /etc/polkit-1/rules.d/50-burpi-usb.rules
fi

# Announce BurPi on the network (mDNS), so the Android app finds it without an IP address.
if [ -d /etc/avahi/services ]; then
  PORT=$(python3 -c 'import sys, tomllib; print(int(tomllib.load(open(sys.argv[1], "rb")).get("burpi", {}).get("port", 8080)))' /etc/burpi/config.toml)
  sed "s/@PORT@/$PORT/" deploy/burpi.avahi-service > /etc/avahi/services/burpi.service
fi

echo "==> Kiosk (full-screen UI on the display)"
KIOSK_NOTE=""
if [ "${BURPI_KIOSK:-1}" = "0" ]; then
  rm -f /etc/xdg/autostart/burpi-kiosk.desktop
  KIOSK_NOTE="skipped (BURPI_KIOSK=0)"
elif ! ls /usr/share/wayland-sessions/*.desktop /usr/share/xsessions/*.desktop >/dev/null 2>&1; then
  KIOSK_NOTE="no desktop installed (Raspberry Pi OS Lite?); use a phone or PC, see docs/install.md"
else
  if ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null; then
    apt-get install -y -qq chromium || apt-get install -y -qq chromium-browser \
      || echo "Could not install Chromium; the kiosk won't start until it is installed"
  fi
  mkdir -p /etc/xdg/autostart
  cp deploy/burpi-kiosk.desktop /etc/xdg/autostart/burpi-kiosk.desktop
  if command -v raspi-config >/dev/null; then
    raspi-config nonint do_boot_behaviour B4 || true   # boot to desktop, logged in
    raspi-config nonint do_blanking 1 || true          # screen never blanks
  fi
  KIOSK_NOTE="starts on the display after a reboot (log: journalctl -t burpi-kiosk)"
fi

echo "==> Boot splash (BurPi logo while the Pi starts)"
if [ "${BURPI_SPLASH:-1}" = "0" ]; then
  SPLASH_NOTE="skipped (BURPI_SPLASH=0)"
elif ./deploy/install-splash.sh; then
  SPLASH_NOTE="BurPi logo from the next reboot"
else
  SPLASH_NOTE="could not be installed; BurPi works without it (retry: sudo ./deploy/install-splash.sh)"
fi

echo "==> Service"
systemctl daemon-reload
systemctl enable burpi-update.path
systemctl start burpi-update.path
systemctl enable burpi.service
if [ -n "$NEED_REBOOT" ]; then
  systemctl stop burpi.service || true
  echo
  echo "$NEED_REBOOT was just enabled and needs a reboot. BurPi starts on its own after:"
  echo "(Kiosk: $KIOSK_NOTE)"
  echo "  sudo reboot"
  exit 0
fi
if ! systemctl restart burpi.service; then
  echo
  echo "BurPi did not start. Last log lines:"
  journalctl -u burpi.service -n 30 --no-pager || true
  exit 1
fi
sleep 2
systemctl --no-pager --lines=5 status burpi.service || true

cat <<EOT

BurPi is installed.
  UI:      http://$(hostname -I | awk '{print $1}'):8080
  Profile: /etc/burpi/config.toml  (edit, then: sudo systemctl restart burpi)
  Logs:    journalctl -u burpi -f
  Updates: Settings > Software in the UI (log: journalctl -u burpi-update)
  Kiosk:   $KIOSK_NOTE
  Splash:  $SPLASH_NOTE
EOT
