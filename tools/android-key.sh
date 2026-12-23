#!/bin/sh
# Makes the signing key for BurPi's Android app, once. See docs/android.md, "Signing key".
#
#   tools/android-key.sh ~/burpi-android-key
#
# Writes the keystore and one text file per GitHub secret to that folder. Keep a backup of the
# folder and never put it in git: whoever has it can sign updates to the app, and if it is lost
# nobody can update without uninstalling first.
set -eu

out=${1:?Usage: tools/android-key.sh FOLDER}
if [ -e "$out" ]; then
  echo "$out already exists. Pick a new folder, so an existing key is never overwritten." >&2
  exit 1
fi
command -v openssl >/dev/null || { echo "Install openssl first." >&2; exit 1; }

umask 077
mkdir -p "$out"
cd "$out"

openssl rand -hex 24 | tr -d '\n' > ANDROID_KEYSTORE_PASSWORD.txt
# The leading // keeps Git Bash on Windows from turning the name into a path.
case "$(uname -s)" in MINGW*|MSYS*) subject="//CN=BurPi" ;; *) subject="/CN=BurPi" ;; esac
openssl req -x509 -newkey rsa:4096 -sha256 -nodes -days 10000 -subj "$subject" \
  -keyout key.pem -out certificate.pem 2>/dev/null
openssl pkcs12 -export -name burpi -inkey key.pem -in certificate.pem \
  -passout file:ANDROID_KEYSTORE_PASSWORD.txt -out burpi-release.jks
rm -f key.pem
openssl base64 -A -in burpi-release.jks -out ANDROID_KEYSTORE_BASE64.txt

echo "Made the signing key in $(pwd)"
echo
openssl x509 -in certificate.pem -noout -fingerprint -sha256
echo
echo "Next: add the four secrets in docs/android.md on GitHub, then back up this folder."
