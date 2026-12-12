#!/bin/sh
# Start the BurPi UI full-screen on the Pi's touch display.
# Started by the desktop session through /etc/xdg/autostart/burpi-kiosk.desktop (see install.sh).
# Log: journalctl -t burpi-kiosk

URL="${BURPI_URL:-http://localhost:8080}"

say() { logger -t burpi-kiosk "$*" 2>/dev/null; echo "burpi-kiosk: $*" >&2; }

# Only one kiosk, also if an older manual autostart entry starts this script too.
if pgrep -f -- "--kiosk $URL" >/dev/null 2>&1; then
  say "already running"
  exit 0
fi

BROWSER=$(command -v chromium || command -v chromium-browser || true)
if [ -z "$BROWSER" ]; then
  say "Chromium is not installed. Run: sudo apt install chromium"
  exit 1
fi

# Wait for BurPi to answer (max ~60 s) so the kiosk never shows an error page.
i=0
until curl -fs "$URL/api/state" >/dev/null 2>&1 || [ $i -ge 60 ]; do
  i=$((i + 1)); sleep 1
done
[ $i -ge 60 ] && say "BurPi did not answer at $URL within 60 s; starting the browser anyway"

say "starting $BROWSER on $URL"
exec "$BROWSER" \
  --kiosk "$URL" \
  --noerrdialogs \
  --disable-infobars \
  --no-first-run \
  --disable-session-crashed-bubble \
  --disable-features=Translate \
  --overscroll-history-navigation=0 \
  --disable-pinch \
  --password-store=basic \
  --autoplay-policy=no-user-gesture-required \
  --check-for-update-interval=31536000
