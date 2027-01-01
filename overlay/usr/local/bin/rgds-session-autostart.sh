#!/bin/sh
# What the RG DS adds to the XP Wayland session, run by labwc's autostart (the
# X11 session starts the same from xp-shell-session).
[ -x /usr/local/bin/rgds-tray.py ] && setsid /usr/local/bin/rgds-tray.py </dev/null >/dev/null 2>&1 &
# Screens off when idle
[ -x /usr/local/bin/rgds-screen-timeout.sh ] && setsid /usr/local/bin/rgds-screen-timeout.sh </dev/null >/dev/null 2>&1 &
