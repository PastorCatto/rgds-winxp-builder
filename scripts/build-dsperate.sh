#!/bin/bash
# Build DSperate (GPL-3.0, https://github.com/beebono/DSperate), a DS emulator
# with an AArch64 recompiler and NEON renderer. Runs on arm64 (the device, or an
# arm64 chroot).
#
#   build-dsperate.sh DESTDIR
#
# Installs into DESTDIR/opt/rgds/dsperate. Needs: build-essential cmake
# ninja-build libsdl2-dev
set -euo pipefail

COMMIT=6e87946d10732cd6d56b6399bdf4d53029086b42      # v4.6.0
URL="https://github.com/beebono/DSperate/archive/$COMMIT.tar.gz"
SHA256=542359f3fd4646e389ad14e1d57c869947b163067ac4b2784ad2df7f2e048a2c
PREFIX=/opt/rgds/dsperate

dest=$(mkdir -p "$1" && readlink -f "$1")$PREFIX
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

curl -fsSL -o "$work/src.tar.gz" "$URL"
echo "$SHA256  $work/src.tar.gz" | sha256sum -c --quiet
mkdir "$work/src"
tar -xzf "$work/src.tar.gz" -C "$work/src" --strip-components=1

cmake -S "$work/src" -B "$work/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DDSPERATE_TESTS=OFF -DDSPERATE_HEADLESS=OFF -DDSPERATE_TUNE=-mcpu=cortex-a55
cmake --build "$work/build"

bin=$(find "$work/build" -type f -perm -u+x -name dsperate | head -n1)
mkdir -p "$dest/legal"
install -m 755 "$bin" "$dest/dsperate"
strip "$dest/dsperate"
cp "$work/src/LICENSE" "$work/src/README.md" "$dest/legal/"
cp "$work/src/src/core/bios/LICENSE.freebios" "$dest/legal/"
echo "$URL" > "$dest/legal/SOURCE"
# What this was built from, so that an image never ships a stale build
sha256sum < "$(readlink -f "$0")" > "$dest/BUILD"
echo "=== installed in $dest"
