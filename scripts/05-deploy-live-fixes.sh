#!/usr/bin/env bash
# Deploy live RG DS fixes over SSH:
#   1. Patches ~/win4wine (proxy.c 480px XP-frame offset fix + top-screen 640x480 XP greeter clamp)
#   2. Rebuilds .local/bridge & reinstalls win4wine-xp-greeter on the RG DS (~20s)
#   3. Installs /usr/local/bin/rgds-osk.py (bottom-screen OSK + Trackpad for login & XP desktop)
#   4. Updates display hooks and restarts LightDM into TOP XP Welcome + BOTTOM OSK/Trackpad!
set -euo pipefail

HOST="${1:-pastorcatto@192.168.86.239}"
KEY="${SSH_KEY:-$HOME/.ssh/rgds_ed25519}"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "=== [1/4] Generating patch from third_party/win4wine ==="
mkdir -p "$ROOT_DIR/patches"
git -C "$ROOT_DIR/third_party/win4wine" diff -- bridge-wm/proxy.c greeter/xwin.c greeter/xp-greeter.c \
    > "$ROOT_DIR/patches/win4wine-rgds-dualscreen.patch"

echo "=== [2/4] Copying patch, OSK, and updated scripts to $HOST ==="
scp -i "$KEY" \
    "$ROOT_DIR/patches/win4wine-rgds-dualscreen.patch" \
    "$ROOT_DIR/overlay/usr/local/bin/rgds-osk.py" \
    "$ROOT_DIR/overlay/usr/share/applications/rgds-osk.desktop" \
    "$ROOT_DIR/overlay/usr/local/sbin/rgds-configure-displays.sh" \
    "$HOST:/tmp/"

echo "=== [3/4] Applying patch, rebuilding proxy.exe & xp-greeter, and installing OSK on $HOST ==="
ssh -t -i "$KEY" "$HOST" '
set -euo pipefail
sudo sh -c "echo \"pastorcatto ALL=(ALL) NOPASSWD: ALL\" > /etc/sudoers.d/99-rgds-setup-tmp && chmod 440 /etc/sudoers.d/99-rgds-setup-tmp"
trap "sudo rm -f /etc/sudoers.d/99-rgds-setup-tmp || true" EXIT

sudo install -m 755 /tmp/rgds-osk.py /usr/local/bin/rgds-osk.py
sudo install -m 644 /tmp/rgds-osk.desktop /usr/share/applications/rgds-osk.desktop
sudo install -m 755 /tmp/rgds-configure-displays.sh /usr/local/sbin/rgds-configure-displays.sh

cd ~/win4wine
git checkout -- bridge-wm/proxy.c greeter/xwin.c greeter/xp-greeter.c
git apply /tmp/win4wine-rgds-dualscreen.patch
./bridge-wm/build.sh
sudo install -m 755 .local/bridge/xp-greeter /usr/local/libexec/win4wine-xp-greeter
# Also update splash/lock binaries if installed
for b in xp-splash xp-lock; do
    [ -f ".local/bridge/$b" ] && [ -f "/usr/local/libexec/win4wine-$b" ] && sudo install -m 755 ".local/bridge/$b" "/usr/local/libexec/win4wine-$b" || true
done

rm -f /tmp/win4wine-rgds-dualscreen.patch /tmp/rgds-osk.py /tmp/rgds-osk.desktop /tmp/rgds-configure-displays.sh
/usr/local/sbin/rgds-configure-displays.sh --primary bottom --session x11
sync

echo "=== [4/4] Restarting LightDM into TOP XP Welcome + BOTTOM OSK/Trackpad ==="
sudo systemctl restart lightdm.service
sleep 3
systemctl is-active lightdm.service
pgrep -af rgds-osk.py || true
'
