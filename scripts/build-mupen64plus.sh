#!/bin/bash
# Build Mupen64Plus for the RG DS. Runs on arm64 (the device, or an arm64 chroot).
#
#   build-mupen64plus.sh PATCHDIR DESTDIR
#
# Installs into DESTDIR/opt/rgds/mupen64plus. Needs: build-essential pkg-config
# libsdl2-dev libpng-dev libfreetype-dev zlib1g-dev libgles-dev libgl-dev
# libglu1-mesa-dev libsamplerate0-dev libspeexdsp-dev cmake ninja-build libegl-dev
set -euo pipefail

VERSION=2.6.0
URL="https://github.com/mupen64plus/mupen64plus-core/releases/download/$VERSION/mupen64plus-bundle-src-$VERSION.tar.gz"
SHA256=297e17180cd76a7b8ea809d1a1be2c98ed5c7352dc716965a80deb598b21e131
PREFIX=/opt/rgds/mupen64plus
# GLideN64 (GPL-2.0): the accurate video plugin, with NEON vertex code
GLN_COMMIT=a04081ad6a966a9413bea63a55f502e0dc98bb18
GLN_URL="https://github.com/gonetz/GLideN64/archive/$GLN_COMMIT.tar.gz"
GLN_SHA256=ef76a7d40edb7f170a5573d20b7fbbd495df3b1a49c4f5f8d02c9a8eb48079e6

patches=$(readlink -f "$1")
dest=$(mkdir -p "$2" && readlink -f "$2")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

curl -fsSL -o "$work/bundle.tar.gz" "$URL"
echo "$SHA256  $work/bundle.tar.gz" | sha256sum -c --quiet
mkdir "$work/src"
tar -xzf "$work/bundle.tar.gz" -C "$work/src" --strip-components=1
for patch in "$patches"/*.patch; do
    patch -d "$work/src" -p1 --fuzz=0 < "$patch"
done

src="$work/src/source"
api="$src/mupen64plus-core/src/api"
for part in core ui-console audio-sdl input-sdl rsp-hle video-rice video-glide64mk2; do
    echo "=== $part"
    flags=()
    # At its own -O3 -flto, Glide64mk2 silently draws no 2D rectangles here:
    # no text, hearts or title logos (GCC 14, arm64)
    [ "$part" != video-glide64mk2 ] || flags=(OPTFLAGS=-O2)
    make -C "$src/mupen64plus-$part/projects/unix" -j"$(nproc)" all install \
        APIDIR="$api" USE_GLES=1 VULKAN=0 PIE=1 PREFIX="$PREFIX" DESTDIR="$dest" LDCONFIG=true "${flags[@]}" \
        > "$work/$part.log" 2>&1 || { tail -40 "$work/$part.log"; exit 1; }
done

echo "=== video-GLideN64"
curl -fsSL -o "$work/gliden64.tar.gz" "$GLN_URL"
echo "$GLN_SHA256  $work/gliden64.tar.gz" | sha256sum -c --quiet
mkdir "$work/gln"
tar -xzf "$work/gliden64.tar.gz" -C "$work/gln" --strip-components=1
cmake -S "$work/gln/src" -B "$work/gln-build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DMUPENPLUSAPI=ON -DEGL=ON -DNEON_OPT=ON -DUSE_SYSTEM_LIBS=ON -DCMAKE_CXX_FLAGS=-mcpu=cortex-a55 \
    -DCMAKE_C_FLAGS=-mcpu=cortex-a55 -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_INSTALL_LIBDIR=lib \
    > "$work/gliden64.log" 2>&1 && cmake --build "$work/gln-build" >> "$work/gliden64.log" 2>&1 &&
    DESTDIR="$dest" cmake --install "$work/gln-build" >> "$work/gliden64.log" 2>&1 ||
    { tail -40 "$work/gliden64.log"; exit 1; }

# Mupen64Plus is GPL-2: keep its licence and our changes beside the binaries
mkdir -p "$dest$PREFIX/legal"
cp "$src/mupen64plus-core/LICENSES" "$dest$PREFIX/legal/"
cp "$patches"/*.patch "$dest$PREFIX/legal/"
cp "$work/gln/LICENSE" "$dest$PREFIX/legal/LICENSE.GLideN64"
printf '%s\n' "$URL" "$GLN_URL" > "$dest$PREFIX/legal/SOURCE"
# A public-domain ROM from the source bundle, for checking an install
cp "$src/mupen64plus-rom/m64p_test_rom.v64" "$dest$PREFIX/"
# What this was built from, so that an image never ships a stale build
cat "$(readlink -f "$0")" "$patches"/*.patch | sha256sum > "$dest$PREFIX/BUILD"
echo "=== installed in $dest$PREFIX"
