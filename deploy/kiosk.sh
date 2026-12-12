#!/bin/sh
# Start the BurPi UI full-screen on the Pi's touch display.
# Called from the desktop session's autostart (see docs/install.md).

URL="${BURPI_URL:-http://localhost:8080}"

# Wait for BurPi to answer (max ~60 s) so the kiosk never shows an error page.
i=0
until curl -fs "$URL/api/state" >/dev/null 2>&1 || [ $i -ge 60 ]; do
  i=$((i + 1)); sleep 1
done

BROWSER=$(command -v chromium || command -v chromium-browser)

exec "$BROWSER" \
  --kiosk "$URL" \
  --noerrdialogs \
  --disable-infobars \
  --no-first-run \
  --disable-session-crashed-bubble \
  --disable-features=Translate \
  --overscroll-history-navigation=0 \
  --disable-pinch \
  --autoplay-policy=no-user-gesture-required \
  --check-for-update-interval=31536000
