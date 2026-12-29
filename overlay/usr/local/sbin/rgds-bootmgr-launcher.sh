#!/usr/bin/env bash
# Launches Windows Boot Manager (BOOTMGR) right before LightDM when 2+ Win4Wine
# shells are installed (e.g., Windows 7 + Windows XP).
# - Exits immediately (<10ms) on single-OS installs.
# - Also exits immediately if /var/lib/rgds-setup/boot-once is present (meaning
#   BOOTMGR just switched uInitrd & rebooted to play the chosen OS's real
#   Plymouth boot animation and go straight into its matching Logon Screen!).
set -u

STATE="$(cat /var/lib/rgds-setup/state 2>/dev/null || echo "")"
[ "$STATE" = "done" ] || exit 0

if [ -f /var/lib/rgds-setup/boot-once ]; then
    rm -f /var/lib/rgds-setup/boot-once
    exit 0
fi

# Only show BOOTMGR when 2 or more Win4Wine shells are installed
COUNT=0
for f in xp-shell.desktop windows7-shell.desktop win2k-shell.desktop reactos-shell.desktop; do
    [ -f "/usr/share/xsessions/$f" ] && COUNT=$((COUNT + 1))
done
[ "$COUNT" -ge 2 ] || exit 0

# Quit Plymouth cleanly before taking VT1 for Xorg BOOTMGR
if command -v plymouth >/dev/null 2>&1; then
    plymouth quit --retain-splash 2>/dev/null || plymouth quit 2>/dev/null || true
fi

export PAN_MESA_DEBUG=noafbc
exec xinit /usr/local/sbin/rgds-bootmgr-client.sh -- /usr/bin/Xorg :0 vt1 -nolisten tcp -nocursor
