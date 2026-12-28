#!/usr/bin/env bash
# Maps rgds-pointer-top (and fallback rgds-touch-top) -> DSI-2 (top 640x480 @ 0,0)
# and rgds-pointer-bottom (and fallback rgds-touch-bottom) -> DSI-1 (bottom 640x480 @ 0,480)
set -u
command -v xinput >/dev/null 2>&1 || exit 0

TOP_OUT="DSI-2"
BOT_OUT="DSI-1"

xinput map-to-output "rgds-pointer-top" "$TOP_OUT" 2>/dev/null || true
xinput map-to-output "rgds-pointer-bottom" "$BOT_OUT" 2>/dev/null || true

TOP_NODE="$(readlink -f /dev/input/rgds-touch-top 2>/dev/null || true)"
BOT_NODE="$(readlink -f /dev/input/rgds-touch-bottom 2>/dev/null || true)"

for id in $(xinput list --id-only 2>/dev/null | sort -n); do
    node="$(xinput list-props "$id" 2>/dev/null | sed -n 's/.*Device Node.*"\(.*\)".*/\1/p' | head -n1)"
    [ -n "$node" ] || continue
    if [ -n "$TOP_NODE" ] && [ "$node" = "$TOP_NODE" ]; then
        xinput map-to-output "$id" "$TOP_OUT" 2>/dev/null || true
    elif [ -n "$BOT_NODE" ] && [ "$node" = "$BOT_NODE" ]; then
        xinput map-to-output "$id" "$BOT_OUT" 2>/dev/null || true
    fi
done
