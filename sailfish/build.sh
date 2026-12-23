#!/bin/bash
# Builds the Sailfish OS app for every phone type and checks it against the Jolla Store's rules.
# Needs Docker; the first run downloads the Sailfish SDK image (about 5 GB).
#
#     sailfish/build.sh                  all three: aarch64, armv7hl, i486
#     sailfish/build.sh aarch64          just one
#
# The packages end up in sailfish/RPMS/. See docs/sailfish.md.
set -euo pipefail

# Apps run on the Sailfish OS version they are built for and newer.
RELEASE=5.0.0.43
# The Jolla Store's own check, pinned to the version this app was last checked with.
VALIDATOR=f4f085718c419cae10a1102f9e6b9894fcc25f29

here=$(cd "$(dirname "$0")" && pwd)
arches=${*:-aarch64 armv7hl i486}

# RPM versions in the Jolla Store may only have digits and periods, and must go up with every
# release: 0.4.0-beta.9 -> 0.4.0.9, 0.4.0-rc.1 -> 0.4.0.51, 0.4.0 -> 0.4.0.99.
version=$(python3 "$here/version.py")

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src" "$work/out" "$here/RPMS"
cp -r "$here"/{harbour-burpi.pro,harbour-burpi.desktop,src,qml,icons,rpm} "$work/src/"
sed -i "s/^Version:.*/Version:    $version/" "$work/src/rpm/harbour-burpi.spec"
git clone -q https://github.com/sailfishos/sdk-harbour-rpmvalidator "$work/validator"
git -C "$work/validator" checkout -q "$VALIDATOR"
chmod -R a+rwX "$work"

docker run --rm --privileged -v "$work:/work" -e RELEASE="$RELEASE" -e ARCHES="$arches" \
    "coderus/sailfishos-platform-sdk:$RELEASE" bash -c '
set -u
build() {
    cp -r /work/src "$HOME/$1" && cd "$HOME/$1" || return 1
    # Qt and Silica are already in the SDK image, so nothing has to be downloaded.
    mb2 -t "SailfishOS-$RELEASE-$1" build || return 1
    cp RPMS/*.rpm /work/out/
}
pids=()
for arch in $ARCHES; do build "$arch" >"/work/out/$arch.log" 2>&1 & pids+=("$arch:$!"); done
failed=0
for p in "${pids[@]}"; do
    if ! wait "${p#*:}"; then echo "== ${p%%:*} failed"; tail -40 "/work/out/${p%%:*}.log"; failed=1; fi
done
exit $failed'

cp "$work"/out/*.rpm "$here/RPMS/"
ls -l "$here/RPMS"

# Same script and rule files as the Jolla Store runs on submitted packages.
status=0
for arch in $arches; do
    rpm="$work/out/harbour-burpi-$version-1.$arch.rpm"
    echo "== Jolla Store check: $(basename "$rpm")"
    docker run --rm -v "$work:/work" "coderus/sailfishos-platform-sdk:$RELEASE" \
        bash /work/validator/rpmvalidation.sh "/work/out/$(basename "$rpm")" || status=1
done
exit $status
