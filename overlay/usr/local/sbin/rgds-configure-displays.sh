#!/usr/bin/env bash
# Configures Anbernic RG DS for X11 Win4Wine Windows XP:
#   - Greeter (Welcome screen): crisp unstretched 640x480 on bottom touchscreen (DSI-1)
#   - Session (after login): true vertical 640x960 stack (DSI-2 top @ 0x0, DSI-1 bottom @ 0x480)
#     with bottom screen as --primary (so XP taskbar & Start menu sit on the bottom screen!)
#   - Independent 1:1 touch mapping via `xinput map-to-output` using deterministic udev symlinks
#
# Usage:
#   /usr/local/sbin/rgds-configure-displays.sh [--primary bottom|top] [--session x11|wayland]
set -euo pipefail

PRIMARY_CHOICE="bottom"
SESSION_MODE=""
while (($#)); do
    case "$1" in
        --primary) PRIMARY_CHOICE="${2:-bottom}"; shift 2 ;;
        --session) SESSION_MODE="${2:-x11}"; shift 2 ;;
        *) echo "Usage: $0 [--primary bottom|top] [--session x11|wayland]" >&2; exit 2 ;;
    esac
done

# Without --session, keep the kind of session that logs on now
if [ -z "$SESSION_MODE" ]; then
    SESSION_MODE="x11"
    grep -qs '^user-session=.*wayland' /etc/lightdm/lightdm.conf.d/95-xp-greeter.conf && SESSION_MODE="wayland"
fi

# Verified from rk3568-anbernic-rg-ds.dtb: dsi@fe060000 = DSI-1 (bottom), dsi@fe070000 = DSI-2 (top)
TOP_OUT="DSI-2"
BOT_OUT="DSI-1"
PRIMARY_OUT="$BOT_OUT"
[ "$PRIMARY_CHOICE" = "top" ] && PRIMARY_OUT="$TOP_OUT"

SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

# 1. Shared X11 touch/pointer-to-output mapper
$SUDO tee /usr/local/bin/rgds-map-touch.sh >/dev/null <<EOF
#!/usr/bin/env bash
# Maps rgds-pointer-top (and fallback rgds-touch-top) -> $TOP_OUT
# and rgds-pointer-bottom (and fallback rgds-touch-bottom) -> $BOT_OUT
set -u
command -v xinput >/dev/null 2>&1 || exit 0

# Primary: map our clean uinput absolute pointer bridges (avoids Wine XI2 touch bug!)
xinput map-to-output "rgds-pointer-top" "$TOP_OUT" 2>/dev/null || true
xinput map-to-output "rgds-pointer-bottom" "$BOT_OUT" 2>/dev/null || true

# Fallback: map raw Goodix devices if rgds-touch2mouse is stopped
TOP_NODE="\$(readlink -f /dev/input/rgds-touch-top 2>/dev/null || true)"
BOT_NODE="\$(readlink -f /dev/input/rgds-touch-bottom 2>/dev/null || true)"

for id in \$(xinput list --id-only 2>/dev/null | sort -n); do
    node="\$(xinput list-props "\$id" 2>/dev/null | sed -n 's/.*Device Node.*"\(.*\)".*/\1/p' | head -n1)"
    [ -n "\$node" ] || continue
    if [ -n "\$TOP_NODE" ] && [ "\$node" = "\$TOP_NODE" ]; then
        xinput map-to-output "\$id" "$TOP_OUT" 2>/dev/null || true
    elif [ -n "\$BOT_NODE" ] && [ "\$node" = "\$BOT_NODE" ]; then
        xinput map-to-output "\$id" "$BOT_OUT" 2>/dev/null || true
    fi
done
EOF
$SUDO chmod 755 /usr/local/bin/rgds-map-touch.sh

# 2. Greeter display hook: BOTH screens stacked vertically!
#    TOP (DSI-2 @ 0x0): crisp 640x480 XP Welcome screen (clamped in xp-greeter during login)
#    BOTTOM (DSI-1 @ 0x480): pure full-screen RG DS On-Screen Keyboard!
$SUDO tee /usr/local/bin/rgds-x11-greeter.sh >/dev/null <<EOF
#!/usr/bin/env bash
if command -v xrandr >/dev/null 2>&1; then
    xrandr --delmonitor RGDS 2>/dev/null || true
    xrandr --output "$TOP_OUT" --mode 640x480 --pos 0x0 --primary \
           --output "$BOT_OUT" --mode 640x480 --pos 0x480 || true
fi
/usr/local/bin/rgds-map-touch.sh || true
[ -f /run/rgds-osk-greeter.pid ] && kill "\$(cat /run/rgds-osk-greeter.pid)" 2>/dev/null || true
rm -f /run/rgds-osk-greeter.pid 2>/dev/null || true
if [ -x /usr/local/bin/rgds-osk.py ]; then
    setsid /usr/local/bin/rgds-osk.py --greeter </dev/null >/dev/null 2>&1 &
    echo \$! > /run/rgds-osk-greeter.pid
fi
EOF
$SUDO chmod 755 /usr/local/bin/rgds-x11-greeter.sh

# 3. Session display hook: stop greeter OSK, set native 1:1 vertical 640x480 stack.
#    Defaults to Split Dual (DSI-2 top 640x480 + DSI-1 bottom 640x480) so Linux apps
#    maximize cleanly to a single screen while Wine (UseXRandR=N) keeps XP Explorer
#    stretching smoothly across 640x960! Respects ~/.config/rgds-display-mode if set.
$SUDO tee /usr/local/bin/rgds-x11-displays.sh >/dev/null <<EOF
#!/usr/bin/env bash
[ -f /run/rgds-osk-greeter.pid ] && kill "\$(cat /run/rgds-osk-greeter.pid)" 2>/dev/null || true
rm -f /run/rgds-osk-greeter.pid 2>/dev/null || true
if command -v xrandr >/dev/null 2>&1; then
    xrandr --delmonitor RGDS 2>/dev/null || true
    xrandr --output "$TOP_OUT" --mode 640x480 --pos 0x0 $([ "$PRIMARY_OUT" = "$TOP_OUT" ] && echo "--primary") \
           --output "$BOT_OUT" --mode 640x480 --pos 0x480 $([ "$PRIMARY_OUT" = "$BOT_OUT" ] && echo "--primary") || true
    MODE="split"
    [ -f "\$HOME/.config/rgds-display-mode" ] && MODE="\$(tr -d '[:space:]' < "\$HOME/.config/rgds-display-mode")"
    if [ "\$MODE" = "unified" ]; then
        xrandr --setmonitor RGDS 640/80x960/120+0+0 "$TOP_OUT,$BOT_OUT" || true
    fi
fi
/usr/local/bin/rgds-map-touch.sh || true
EOF
$SUDO chmod 755 /usr/local/bin/rgds-x11-displays.sh

# 4. LightDM hooks
$SUDO mkdir -p /etc/lightdm/lightdm.conf.d
$SUDO tee /etc/lightdm/lightdm.conf.d/50-rgds-displays.conf >/dev/null <<'EOF'
[Seat:*]
xserver-command=/usr/local/sbin/rgds-xorg-wrapper.sh
display-setup-script=/usr/local/bin/rgds-x11-greeter.sh
greeter-setup-script=/usr/local/bin/rgds-x11-greeter.sh
session-setup-script=/usr/local/bin/rgds-x11-displays.sh
EOF

# 5. Select X11 (xp-shell) vs Wayland (xp-shell-wayland) default in LightDM greeter config
WANT_SESSION="xp-shell"
[ "$SESSION_MODE" = "wayland" ] && WANT_SESSION="xp-shell-wayland"

if [ -f /etc/lightdm/lightdm.conf.d/95-xp-greeter.conf ]; then
    $SUDO sed -i "s/^user-session=.*/user-session=$WANT_SESSION/" /etc/lightdm/lightdm.conf.d/95-xp-greeter.conf
fi
if [ "$SESSION_MODE" = "x11" ] && [ -f /usr/share/wayland-sessions/xp-shell-wayland.desktop ]; then
    $SUDO mv /usr/share/wayland-sessions/xp-shell-wayland.desktop /opt/rgds-xp/xp-shell-wayland.desktop.disabled
fi
# Hook vertical stacking + 1:1 touch + XP tray companion directly into xp-shell-session
if [ -f /usr/local/bin/xp-shell-session ] && ! grep -q "rgds-x11-displays.sh" /usr/local/bin/xp-shell-session; then
    $SUDO sed -i '2i /usr/local/bin/rgds-x11-displays.sh || true' /usr/local/bin/xp-shell-session
fi
if [ -f /usr/local/bin/xp-shell-session ] && ! grep -q "rgds-tray.py" /usr/local/bin/xp-shell-session; then
    $SUDO sed -i '/rgds-x11-displays.sh/a [ -x /usr/local/bin/rgds-tray.py ] && setsid /usr/local/bin/rgds-tray.py </dev/null >/dev/null 2>&1 &' /usr/local/bin/xp-shell-session
fi
# Also update user's saved ~/.dmrc so LightDM picks the new default immediately
rm -f "$HOME/.dmrc"

# 6. Update ~/.config/win4wine/session.json too
CFG="$HOME/.config/win4wine/session.json"
if [ -f "$CFG" ] && command -v jq >/dev/null 2>&1; then
    TMP="$(mktemp)"
    jq --arg top "$TOP_OUT" --arg bot "$BOT_OUT" --arg pri "$PRIMARY_OUT" '
        .outputs = {
            ($top): { "scale": 1, "position": "0,0" },
            ($bot): { "scale": 1, "position": "0,480" }
        }
        | .primary = $pri
        | .readiness_timeout = 90
        | .huge_pages = false
        | .tear_free = false
    ' "$CFG" > "$TMP"
    mv "$TMP" "$CFG"
    echo "Updated $CFG (session=$WANT_SESSION, primary=$PRIMARY_OUT)."
fi
echo "Configured RG DS displays: greeter=top 640x480 + bottom OSK, session=unified 640x960 ($TOP_OUT @ 0x0, $BOT_OUT @ 0x480, primary=$PRIMARY_OUT, mode=$WANT_SESSION)."
