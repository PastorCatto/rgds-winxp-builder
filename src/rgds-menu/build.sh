#!/bin/sh
# Build the desktop menu DLL (XP's shell is 32-bit).
#
#   build.sh [OUTPUT]      default: into the overlay
set -eu
here=$(dirname "$(readlink -f "$0")")
out=${1:-$here/../../overlay/usr/local/share/rgds/rgds-menu.dll}
mkdir -p "$(dirname "$out")"
i686-w64-mingw32-gcc -shared -O2 -Wall -Wextra -static-libgcc -Wl,--kill-at -Wl,--no-insert-timestamp \
    -o "$out" "$here/rgds-menu.c" "$here/rgds-menu.def" -lshell32 -lole32 -luuid -luser32
i686-w64-mingw32-strip "$out"
echo "built $out"
