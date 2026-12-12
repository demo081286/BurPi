#!/bin/sh
# Install the BurPi boot splash (a Plymouth theme) and make it the default.
# Called by install.sh; can also be run on its own from the repo folder:
#   sudo ./deploy/install-splash.sh
# Takes effect at the next reboot. Skip it with BURPI_SPLASH=0 when running install.sh.
set -eu

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
HERE=$(dirname "$0")
THEME_DIR=/usr/share/plymouth/themes/burpi

apt-get install -y -qq plymouth
# Text for boot messages and password prompts. The splash works without it.
apt-get install -y -qq plymouth-label >/dev/null 2>&1 || true

mkdir -p "$THEME_DIR"
cp "$HERE"/plymouth/burpi/burpi.plymouth "$HERE"/plymouth/burpi/burpi.script \
   "$HERE"/plymouth/burpi/logo.png "$HERE"/plymouth/burpi/dot.png "$THEME_DIR/"

if command -v plymouth-set-default-theme >/dev/null 2>&1; then
  plymouth-set-default-theme burpi
else
  mkdir -p /etc/plymouth
  printf '[Daemon]\nTheme=burpi\n' > /etc/plymouth/plymouthd.conf
fi

# Plymouth starts from the initramfs when the Pi boots with one, so the theme must be in it.
if command -v update-initramfs >/dev/null 2>&1 && ls /boot/initrd.img-* >/dev/null 2>&1; then
  update-initramfs -u
fi

# The kernel only shows the splash with "splash" on its command line. "quiet" hides kernel
# messages, plymouth.ignore-serial-consoles keeps the serial console from taking over the screen
# and logo.nologo hides the raspberries in the top corner.
CMDLINE=""
for f in /boot/firmware/cmdline.txt /boot/cmdline.txt; do
  if [ -f "$f" ]; then CMDLINE="$f"; break; fi
done
if [ -n "$CMDLINE" ]; then
  [ -f "$CMDLINE.burpi-bak" ] || cp "$CMDLINE" "$CMDLINE.burpi-bak"
  for opt in quiet splash plymouth.ignore-serial-consoles logo.nologo; do
    # cmdline.txt is a single line; add the option at the end of it unless it is there already.
    if ! grep -qE "(^| )$opt( |\$)" "$CMDLINE"; then
      sed -i "1 s/\$/ $opt/" "$CMDLINE"
    fi
  done
else
  echo "No cmdline.txt found: add 'quiet splash' to the kernel command line to see the splash."
fi

echo "BurPi boot splash installed. It shows from the next reboot."
