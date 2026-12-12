# Android app

The BurPi app for Android lets you brew from your phone: it finds BurPi on your network, shows
the same screens as the touch display, and sends a notification when it's time to add hops, when a
step needs you, or when a safety fault locks the heaters.

## Install

1. On the phone, open the [latest release](https://github.com/demo081286/BurPi/releases) (or a
   pre-release, for the Beta channel) and download `BurPi-vX.Y.Z.apk` from **Assets**.
2. Open the file. Android asks you to allow installs from your browser or file manager the first
   time.
3. Open BurPi and allow notifications.

Android 8.0 or newer is needed. To update, install the APK from a newer release on top.

## Connecting

The phone must be on the same network as BurPi (the same WiFi, or a network that is routed to it).
BurPi's API only answers on the local network ([access.py](../burpi/access.py)), so the app doesn't
work over mobile data or from outside your home, unless you reach your home network through a VPN
and add it to `[security] allowed_networks`.

The app looks for BurPi in two ways at once:

- **mDNS**: BurPi announces itself as `_burpi._tcp` through avahi. `install.sh` and the Update
  button install the announcement (`/etc/avahi/services/burpi.service`).
- **Scan**: it also asks every address in the phone's own subnet (for example 192.168.1.1–254) on
  port 8080. This finds older BurPis and works on networks that block multicast.

If neither finds it, type the address under **Or type the address**. It is shown on BurPi's screen
under Settings › Network. Add the port if it isn't 8080 (`192.168.1.50:8081`).

The app remembers the BurPi you used and opens it straight away next time. When it can't reach it,
it offers **Try again** and **Choose another BurPi**. Pressing Back on BurPi's main screen also goes
back to the list.

## How it works

The app is a small native Kotlin shell around BurPi's own web UI, which it loads from the Pi
itself. That way the app always matches the BurPi it talks to: same features, same languages, and
new features arrive with BurPi updates without a new app.

The app adds what a browser tab can't do (see `nativeApp` in `web/app.js`):

- **Notifications** for alerts (hop additions, steps that need you, boil reached, safety faults)
  while the app is in the background. With the app open, the phone vibrates and the page shows
  the alert as usual.
- **While BurPi heats** (a brew, manual mode or autotune) the app keeps the screen on, and keeps the
  connection open in the background with a "BurPi is working" notification. It stops as soon as
  BurPi is idle or you close the app. Alerts from the background depend on Android letting the
  app run; on phones with aggressive battery savers, set BurPi's battery use to "Unrestricted".
- Links to other sites (Brewfather, GitHub) open in your browser. Only BurPi's own address, or
  its new address after you change its IP in Settings › Network, is shown inside the app.

## Building

The code is in [`android/`](../android). You need JDK 17 and the Android SDK (Android Studio has
both).

```bash
cd android
./gradlew testDebugUnitTest assembleDebug   # app/build/outputs/apk/debug/app-debug.apk
```

The app's version comes from `__version__` in `burpi/__init__.py`, so it always matches the BurPi
release it ships with. The Tests workflow builds a debug APK for every pull request (Actions run >
Artifacts), and the Release workflow attaches `BurPi-vX.Y.Z.apk` to every release, beta included.

### Signing key (maintainers)

Android only installs an update on top of an existing app when both are signed with the same key.
Create the key once and keep a backup of it: if it is lost, everyone has to uninstall the app
before installing a new version.

```bash
keytool -genkeypair -v -keystore burpi-release.jks -alias burpi -keyalg RSA -keysize 4096 -validity 10000
base64 -w0 burpi-release.jks > burpi-release.jks.b64
```

Add four repository secrets under **Settings > Secrets and variables > Actions**:

| Secret | Value |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | the contents of `burpi-release.jks.b64` |
| `ANDROID_KEYSTORE_PASSWORD` | the keystore password |
| `ANDROID_KEY_ALIAS` | `burpi` |
| `ANDROID_KEY_PASSWORD` | the key password (the same as the keystore password unless you chose another) |

Without them the Release workflow still attaches an APK, signed with a throwaway debug key and
marked with a warning in the run. It installs, but the next release can't be installed over it.
