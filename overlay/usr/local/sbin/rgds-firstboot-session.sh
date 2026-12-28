#!/usr/bin/env bash
# First-boot X11 orchestrator for Anbernic RG DS 3-Stage Windows XP Setup.
# Dispatches cleanly based on /var/lib/rgds-setup/state:
#   stage1 -> VGA Blue Text-Mode Setup (ISO + eMMC backup/restore + Plymouth XP boot extract)
#   stage2 -> Official Windows XP GUI Setup (WINNTBBU.DLL + Box64/Win4Wine install)
#   stage3 -> Official Windows XP OOBE (TITLE.WMA + Display/Wi-Fi/Account/Avatars -> LightDM)
set -euo pipefail

STATE_FILE="/var/lib/rgds-setup/state"
STATE="$(cat "$STATE_FILE" 2>/dev/null || echo stage1)"

if [ "$STATE" = "done" ]; then
    systemctl disable rgds-firstboot.service 2>/dev/null || true
    systemctl enable --now lightdm.service
    exit 0
fi

# Ensure Plymouth yields VT cleanly before Xorg takes tty7
if command -v plymouth >/dev/null 2>&1; then
    plymouth quit --retain-splash 2>/dev/null || true
fi

# Launch Xorg cleanly on :0 (using our Panfrost noafbc wrapper) and run the active stage UI
exec xinit /usr/local/sbin/rgds-firstboot-client.sh "$STATE" -- /usr/local/sbin/rgds-xorg-wrapper.sh :0 vt7 -nolisten tcp -novtswitch
