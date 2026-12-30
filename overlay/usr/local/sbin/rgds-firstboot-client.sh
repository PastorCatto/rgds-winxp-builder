#!/usr/bin/env bash
# Runs inside X11 :0 started by rgds-firstboot-session.sh
set -euo pipefail
STATE="${1:-stage1}"

# Configure native 640x480 stacked dual displays (DSI-2 top +0+0, DSI-1 bottom +0+480) + 1:1 touch
if command -v xrandr >/dev/null 2>&1; then
    xrandr --output DSI-2 --mode 640x480 --pos 0x0 --primary \
           --output DSI-1 --mode 640x480 --pos 0x480 || true
fi
# Wait briefly for uinput touch pointers to register in Xorg, then map top & bottom 1:1
for _ in 1 2 3 4 5; do
    /usr/local/bin/rgds-map-touch.sh 2>/dev/null || true
    xinput list --name-only 2>/dev/null | grep -q "rgds-pointer-bottom" && break
    sleep 0.5
done
/usr/local/bin/rgds-map-touch.sh 2>/dev/null || true
xset s off -dpms s noblank 2>/dev/null || true

OS_MODE="$(cat /var/lib/rgds-setup/os 2>/dev/null || echo xp)"

if [ "$OS_MODE" = "win7" ]; then
    case "$STATE" in
        stage1) exec python3 /usr/local/sbin/rgds-win7-stage1.py ;;
        stage2) exec python3 /usr/local/sbin/rgds-win7-stage2.py ;;
        stage3) exec python3 /usr/local/sbin/rgds-win7-stage3.py ;;
        *)      exit 0 ;;
    esac
fi

case "$STATE" in
    stage1) exec python3 /usr/local/sbin/rgds-stage1-setup.py ;;
    stage2) exec python3 /usr/local/sbin/rgds-stage2-gui-setup.py ;;
    stage3) exec python3 /usr/local/sbin/rgds-stage3-oobe.py ;;
    *)      exit 0 ;;
esac
