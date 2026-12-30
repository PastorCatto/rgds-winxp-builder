#!/usr/bin/env bash
# Replaces the Windows XP Desktop "Internet Explorer" icon with Chromium
# using the classic 2008 Windows XP glossy Chrome icon, and sets Chromium
# as the default Linux browser.
#
# Usage: rgds-setup-desktop-browser.sh [username]
set -euo pipefail

TARGET_USER="${1:-$(id -un)}"
USER_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6 || echo "/home/$TARGET_USER")"
ICON_PNG="/usr/share/icons/rgds/chromium-xp-classic.png"
ICON_ICO="/usr/share/icons/rgds/chromium-xp-classic.ico"

# 1. Point chromium.desktop at our classic 2008 XP glossy Chrome icon so
#    win4wine's linux-apps-watch automatically uses it in Start Menu & taskbar!
if [ -f /usr/share/applications/chromium.desktop ] && [ -f "$ICON_PNG" ]; then
    sed -i "s|^Icon=.*|Icon=$ICON_PNG|" /usr/share/applications/chromium.desktop
fi

# 2. Set Chromium as system default x-www-browser
if [ -x /usr/bin/chromium ]; then
    update-alternatives --set x-www-browser /usr/bin/chromium 2>/dev/null || true
    su - "$TARGET_USER" -c 'xdg-settings set default-web-browser chromium.desktop' 2>/dev/null || true
fi

# 3. Hide IE6 Desktop CLSID {871C5380-42A0-1069-A2EA-08002B30309D} & place Chromium.lnk on Desktop
WINE_BIN="$USER_HOME/win4wine/.local/wine-box64/bin/wine"
for PFX in "$USER_HOME/win4wine/.local/shared" "$USER_HOME/win4wine/.local/shells/xp"; do
    [ -d "$PFX" ] || continue
    if [ -x "$WINE_BIN" ]; then
        for SUB in NewStartPanel ClassicStartMenu; do
            su - "$TARGET_USER" -c "env -u DISPLAY WINEPREFIX='$PFX' '$WINE_BIN' reg add 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\HideDesktopIcons\\$SUB' /v '{871C5380-42A0-1069-A2EA-08002B30309D}' /t REG_DWORD /d 1 /f >/dev/null 2>&1 || true"
        done
    fi
done

SHARED="$USER_HOME/win4wine/.local/shared"
if [ -d "$SHARED/drive_c" ]; then
    mkdir -p "$SHARED/drive_c/xp/linux-apps/icons" "$SHARED/drive_c/users/Public/Desktop"
    # This script runs as root: hand the folders to the user first, or linux-apps
    # cannot put linux-launch.exe there and no Linux shortcut opens.
    chown -R "$TARGET_USER:$TARGET_USER" \
        "$SHARED/drive_c/xp/linux-apps" "$SHARED/drive_c/users/Public/Desktop"
    if [ -f "$ICON_ICO" ]; then
        cp -f "$ICON_ICO" "$SHARED/drive_c/xp/rgds-chrome-xp.ico"
        cp -f "$ICON_ICO" "$SHARED/drive_c/xp/linux-apps/icons/chromium.desktop.ico"
    fi
    # Trigger win4wine linux-apps once if chromium shortcut isn't generated yet
    SRC_LNK="$SHARED/drive_c/ProgramData/Microsoft/Windows/Start Menu/Programs/Internet/Chromium Web Browser (Linux).lnk"
    if [ ! -f "$SRC_LNK" ] && [ -x "$USER_HOME/win4wine/.local/bridge/linux-apps" ] && [ -x "$WINE_BIN" ]; then
        su - "$TARGET_USER" -c "'$USER_HOME/win4wine/.local/bridge/linux-apps' '$SHARED' --wine '$WINE_BIN' >/dev/null 2>&1 || true"
    fi
    if [ -f "$SRC_LNK" ]; then
        cp -f "$SRC_LNK" "$SHARED/drive_c/users/Public/Desktop/Chromium.lnk"
    fi
    chown -R "$TARGET_USER:$TARGET_USER" \
        "$SHARED/drive_c/xp/rgds-chrome-xp.ico" \
        "$SHARED/drive_c/xp/linux-apps/icons/chromium.desktop.ico" \
        "$SHARED/drive_c/users/Public/Desktop" 2>/dev/null || true
fi
echo "Configured Chromium with classic XP Chrome icon on Desktop (IE6 hidden)."
