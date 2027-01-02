#!/usr/bin/env bash
# Collects what an XP image ships already compiled, from an RG DS (or any Debian
# 13 ARM64 machine) where the win4wine of scripts/xp-upstream.sh with its patches
# has been set up: .local/bridge and .local/labwc-install, and Mupen64Plus and DSperate
# from /opt/rgds (scripts/build-mupen64plus.sh and build-dsperate.sh, installed
# there). Nothing compiled holds Microsoft files.
#
# The device's sources must match that commit plus the patches exactly, so that a
# stale build is never shipped. After copying changed sources to the device,
# rebuild there before running this.
#
# Usage: scripts/07-harvest-prebuilt.sh user@host /path/to/win4wine/on/device
set -euo pipefail

[ $# = 2 ] || { sed -n '2,13p' "$0" >&2; exit 2; }
HOST=$1 REMOTE=$2
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PARENT_DIR="$(cd "$REPO_DIR/.." && pwd)"
WIN4WINE_SRC="${WIN4WINE_SRC:-$PARENT_DIR/third_party/win4wine}"
CACHE_ROOT="${CACHE_ROOT:-$PARENT_DIR/work/cache}"
. "$REPO_DIR/scripts/xp-upstream.sh"
OUT="$CACHE_ROOT/prebuilt-$XP_LABEL"
WINE_OUT="$CACHE_ROOT/wine-install-$XP_LABEL"
# From scripts/wine-package.sh: Wine with its licenses
WINE_TAR="${WINE_TAR:-$CACHE_ROOT/$XP_LABEL/win4wine-wine-$XP_LABEL-linux-amd64.tar.xz}"
SSH="ssh ${SSH_OPTS:--i $HOME/.ssh/rgds_ed25519}"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

echo "=== Checking the device's sources"
mkdir "$tmp/src"
git -C "$WIN4WINE_SRC" archive "$XP_BASE" | tar -x -C "$tmp/src"
for p in "$XP_PATCHES"/*.patch; do
    patch -s -p1 --forward --fuzz=0 --no-backup-if-mismatch -d "$tmp/src" -i "$p"
done
(cd "$tmp/src" && find . -type f -print0 | sort -z | xargs -0 md5sum) > "$tmp/sources.md5"
if ! $SSH "$HOST" "cd '$REMOTE' && md5sum --quiet -c -" < "$tmp/sources.md5"; then
    echo "Error: the device's sources differ from $XP_LABEL plus $XP_PATCHES (files above)." >&2
    exit 1
fi

echo "=== Copying the compiled parts"
$SSH "$HOST" "cd '$REMOTE/.local' && [ -x labwc-install/bin/labwc ] && [ -x bridge/supervisor ] &&
    tar -cf - --exclude=bridge/win4wine-sources bridge labwc-install" > "$tmp/prebuilt.tar"
rm -rf "$OUT.new" && mkdir -p "$OUT.new"
tar -xf "$tmp/prebuilt.tar" -C "$OUT.new"
cat "$XP_PATCHES"/*.patch | sha256sum > "$OUT.new/PATCHES"
rm -rf "$OUT" && mv "$OUT.new" "$OUT"

echo "=== Copying Mupen64Plus"
MUPEN_OUT="$CACHE_ROOT/mupen64plus-$MUPEN_VERSION"
if [ "$($SSH "$HOST" 'cat /opt/rgds/mupen64plus/BUILD')" != "$MUPEN_STAMP" ]; then
    echo "Error: build Mupen64Plus on the device again with scripts/build-mupen64plus.sh" >&2
    exit 1
fi
$SSH "$HOST" 'tar -C /opt/rgds/mupen64plus -cf - .' > "$tmp/mupen.tar"
rm -rf "$MUPEN_OUT.new" && mkdir -p "$MUPEN_OUT.new"
tar -xf "$tmp/mupen.tar" -C "$MUPEN_OUT.new"
rm -rf "$MUPEN_OUT" && mv "$MUPEN_OUT.new" "$MUPEN_OUT"

echo "=== Copying DSperate"
DSPERATE_OUT="$CACHE_ROOT/dsperate"
if [ "$($SSH "$HOST" 'cat /opt/rgds/dsperate/BUILD')" != "$DSPERATE_STAMP" ]; then
    echo "Error: build DSperate on the device again with scripts/build-dsperate.sh" >&2
    exit 1
fi
$SSH "$HOST" 'tar -C /opt/rgds/dsperate -cf - .' > "$tmp/dsperate.tar"
rm -rf "$DSPERATE_OUT.new" && mkdir -p "$DSPERATE_OUT.new"
tar -xf "$tmp/dsperate.tar" -C "$DSPERATE_OUT.new"
rm -rf "$DSPERATE_OUT" && mv "$DSPERATE_OUT.new" "$DSPERATE_OUT"

echo "=== Unpacking Wine"
rm -rf "$WINE_OUT.new" && mkdir -p "$WINE_OUT.new"
tar -xJf "$WINE_TAR" -C "$WINE_OUT.new" --strip-components=1
rm -rf "$WINE_OUT" && mv "$WINE_OUT.new" "$WINE_OUT"
du -sh "$OUT/bridge" "$OUT/labwc-install" "$MUPEN_OUT" "$DSPERATE_OUT" "$WINE_OUT"
