#!/bin/sh
# Install BurPi on Raspberry Pi OS (Bookworm or newer). Run from the repo folder:
#   sudo ./deploy/install.sh config/braumeister-plus-50.toml
set -eu

PROFILE="${1:-config/braumeister-plus-50.toml}"
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
[ -f "$PROFILE" ] || { echo "Profile not found: $PROFILE"; exit 1; }

echo "==> Packages"
apt-get update -qq
apt-get install -y -qq python3 python3-gpiozero python3-spidev python3-lgpio curl

echo "==> Enable SPI (MAX31865) and 1-wire (DS18B20)"
raspi-config nonint do_spi 0 || true
raspi-config nonint do_onewire 0 || true

echo "==> Files"
id burpi >/dev/null 2>&1 || useradd --system --no-create-home --groups gpio,spi burpi
mkdir -p /opt/burpi /etc/burpi
cp -r burpi web recipes config /opt/burpi/
cp deploy/kiosk.sh /opt/burpi/kiosk.sh && chmod +x /opt/burpi/kiosk.sh
[ -f /etc/burpi/config.toml ] || cp "$PROFILE" /etc/burpi/config.toml
cp deploy/burpi.service /etc/systemd/system/burpi.service

echo "==> Service"
systemctl daemon-reload
systemctl enable --now burpi.service
sleep 2
systemctl --no-pager --lines=5 status burpi.service || true

cat <<EOF

BurPi is installed.
  UI:      http://$(hostname -I | awk '{print $1}'):8080
  Profile: /etc/burpi/config.toml  (edit, then: sudo systemctl restart burpi)
  Logs:    journalctl -u burpi -f

For the full-screen touch UI, see docs/install.md ("Kiosk mode").
EOF
