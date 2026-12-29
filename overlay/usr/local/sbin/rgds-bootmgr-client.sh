#!/usr/bin/env bash
# Xorg client for Windows Boot Manager: stacks DSI-2 (top) + DSI-1 (bottom) & maps touch 1:1.
set -u
if command -v xrandr >/dev/null 2>&1; then
    xrandr --delmonitor RGDS 2>/dev/null || true
    xrandr --output DSI-2 --mode 640x480 --pos 0x0 --primary \
           --output DSI-1 --mode 640x480 --pos 0x480 || true
fi
/usr/local/bin/rgds-map-touch.sh 2>/dev/null || true
exec /usr/local/sbin/rgds-bootmgr.py
