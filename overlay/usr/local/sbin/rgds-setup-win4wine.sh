#!/usr/bin/env bash
# On-device (non-root user with sudo) installer for Win4Wine (Windows XP SP3) + Box64 on RG DS.
# Uses pre-staged assets from /opt/rgds-xp/ so it does not re-download Wine or XP ISO.
#
# Usage (as your normal login user, NOT root):
#   /usr/local/sbin/rgds-setup-win4wine.sh [--primary top|bottom] [--jobs N] [extra setup.sh args...]
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
    echo "Error: run this as your normal desktop user (with sudo), NOT as root!" >&2
    exit 1
fi

PRIMARY_CHOICE="top"
BUILD_JOBS="2"
EXTRA_ARGS=()
while (($#)); do
    case "$1" in
        --primary) PRIMARY_CHOICE="${2:-top}"; shift 2 ;;
        --jobs) BUILD_JOBS="${2:-2}"; shift 2 ;;
        *) EXTRA_ARGS+=("$1"); shift ;;
    esac
done

SRC="/opt/rgds-xp"
DEST="$HOME/win4wine"
ISO="$SRC/WindowsXPSP3.iso"
BOX64_LIBS="/usr/lib/box64-x86_64-linux-gnu"

if [ ! -d "$SRC/win4wine" ] || [ ! -f "$ISO" ]; then
    echo "Error: staged assets not found in $SRC. Run scripts/04-stage-win4wine.sh on host first." >&2
    exit 1
fi

if ! command -v box64 >/dev/null 2>&1; then
    echo "Error: box64 not found in PATH." >&2
    exit 1
fi

echo "=== [1/5] Enabling ntsync kernel module (Linux 7.3+) for faster Wine sync ==="
sudo modprobe ntsync 2>/dev/null || true
echo ntsync | sudo tee /etc/modules-load.d/ntsync.conf >/dev/null || true

echo "=== [2/5] Preparing $DEST from staged /opt/rgds-xp/win4wine ==="
if [ ! -f "$DEST/.local/wine-install/lib/wine/x86_64-unix/ntdll.so" ]; then
    echo "  Syncing staged win4wine + prebuilt Wine 11.0 into $DEST..."
    mkdir -p "$DEST"
    rsync -rlt --no-owner --no-group "$SRC/win4wine/" "$DEST/"
else
    echo "  $DEST already has complete staged wine-install; preserving existing directory."
fi

echo "=== [3/5] Verifying Box64 + Wine ==="
box64 --version
BOX64_LD_LIBRARY_PATH="$BOX64_LIBS" box64 "$DEST/.local/wine-install/bin/wine" --version

echo "=== [4/5] Running win4wine setup.sh for Windows XP SP3 (X11 + Wayland + Greeter, jobs=$BUILD_JOBS) ==="
cd "$DEST"
# Note: On ARM64+Box64, `wineboot -u` inside Xvfb can exit with SIGKILL after completion;
# if assets are already extracted and the XP template prefix doesn't exist yet, create it
# headless first (which exits 0 cleanly) and then let setup.sh finish themes/additions/sessions.
if [ ! -f "$DEST/.local/shells/xp/xp-shell.json" ]; then
    mkdir -p "$DEST/.local/tmp"
    if [ ! -f "$DEST/.local/assets/manifest.json" ]; then
        TMPDIR="$DEST/.local/tmp" "$DEST/.local/bin/w4w" extract "$ISO" "$DEST/.local/assets"
    fi
    if [ ! -x "$DEST/.local/wine-box64/bin/wine" ]; then
        "$DEST/scripts/box64-wine.sh" "$DEST/.local/wine-install" "$DEST/.local/wine-box64" --libs "$BOX64_LIBS"
    fi
    rm -rf "$DEST/.local/shells/xp"
    env -u DISPLAY "$DEST/.local/bin/w4w" create "$DEST/.local/assets" "$DEST/.local/shells/xp" \
        --home "$HOME" --wine "$DEST/.local/wine-box64/bin/wine"
    touch "$DEST/.local/shells/xp/.theme-pending"
fi
/usr/local/sbin/rgds-power-hook.sh "$DEST/.local/wine-box64/bin/wine"
if [ -x "$DEST/.local/labwc-install/bin/labwc" ]; then export RGDS_PREBUILT_LABWC=1; fi
scripts/setup.sh \
    --shell xp \
    --media "$ISO" \
    --greeter \
    --wayland \
    --dpi 96 \
    --jobs "$BUILD_JOBS" \
    --box64-libs "$BOX64_LIBS" \
    "${EXTRA_ARGS[@]}"

echo "=== [5/5] Configuring RG DS stacked dual-screen layout (primary=$PRIMARY_CHOICE) + Wine ALSA & 640x960 ==="
for PFX in "$DEST/.local/shared" "$DEST/.local/shells/xp"; do
    [ -d "$PFX" ] || continue
    env -u DISPLAY WINEPREFIX="$PFX" "$DEST/.local/wine-box64/bin/wine" reg add "HKCU\\Software\\Wine\\Drivers" /v Audio /t REG_SZ /d alsa /f >/dev/null 2>&1 || true
done
/usr/local/sbin/rgds-configure-displays.sh --primary "$PRIMARY_CHOICE" --session wayland
/usr/local/sbin/rgds-xp-shortcuts.sh || true

echo
echo "Done! Reboot to launch into the Windows XP logon screen."
echo "Tip: In LightDM you can pick either 'XP Shell (Wine, Wayland)' (recommended for dual-screen handhelds) or 'XP Shell (Wine, X11)'."
echo "Tip: If top/bottom screens appear swapped, run: /usr/local/sbin/rgds-configure-displays.sh --primary bottom"
