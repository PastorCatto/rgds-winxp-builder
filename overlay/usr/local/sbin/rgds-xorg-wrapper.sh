#!/bin/sh
# Disable Mali-G52 Panfrost AFBC tile compression on RK3568 dual-DSI Xorg glamor
# (eliminates half-screen redraw garble while keeping hardware 3D acceleration)
export PAN_MESA_DEBUG=noafbc
exec /usr/bin/X "$@"
