#!/usr/bin/env bash
# Builds a clean, legal, distributable BYO-ISO Armbian Debian 13 (Trixie) ARM64 image
# for the Anbernic RG DS with the full 3-Stage Windows XP Setup & OOBE pipeline.
#
# ZERO Microsoft files, ZERO personal credentials, ZERO proprietary emulators!
#
# Usage: sudo ./scripts/06-build-distributable-image.sh [--os xp|win7] [output-name]
set -euo pipefail

export PATH="$PATH:/usr/sbin:/sbin"

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run with sudo." >&2
    exit 1
fi

OS_MODE="xp"
OUT_NAME=""
while [ $# -gt 0 ]; do
    case "$1" in
        --os) OS_MODE="$2"; shift 2 ;;
        --os=*) OS_MODE="${1#--os=}"; shift ;;
        *) OUT_NAME="$1"; shift ;;
    esac
done

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PARENT_DIR="$(cd "$REPO_DIR/.." && pwd)"
if [ -z "$OUT_NAME" ]; then
    if [ "$OS_MODE" = "win7" ]; then
        OUT_NAME="rgds-win7-byo-iso"
    else
        OUT_NAME="RGDS-WinXP-BYO-ISO-v1.3"
    fi
fi

# Locate base Armbian image and pre-cached open-source assets
ARMBIAN_XZ="${ARMBIAN_XZ:-$(ls "$REPO_DIR"/images/Armbian_*rg-ds*trixie*.img.xz "$PARENT_DIR"/images/Armbian_*rg-ds*trixie*.img.xz 2>/dev/null | head -n1 || true)}"
if [ "$OS_MODE" = "win7" ] && [ -d "$PARENT_DIR/win4wine-aero" ]; then
    WIN4WINE_SRC="${WIN4WINE_SRC:-$PARENT_DIR/win4wine-aero}"
else
    WIN4WINE_SRC="${WIN4WINE_SRC:-$([ -d "$REPO_DIR/third_party/win4wine" ] && echo "$REPO_DIR/third_party/win4wine" || echo "$PARENT_DIR/third_party/win4wine")}"
fi
CACHE_ROOT="${CACHE_ROOT:-$([ -d "$REPO_DIR/work/cache" ] && echo "$REPO_DIR/work/cache" || echo "$PARENT_DIR/work/cache")}"
WINE_CACHE="$CACHE_ROOT/wine-install"
W4W_BIN="$CACHE_ROOT/win4wine-v0.21.0/w4w-linux-arm64"
BRIDGE_CACHE="$CACHE_ROOT/bridge-arm64"
BRIDGE_WIN7_EXTRA="$CACHE_ROOT/bridge-arm64-win7"
WINE_AERO_BUILD="$PARENT_DIR/win4wine-aero/.local/wine-build-release"
BOX64_DEB="$(ls "$CACHE_ROOT"/box64/box64-generic-arm_*.deb 2>/dev/null | head -n1 || true)"
# XP is upstream win4wine with the RG DS patches, on Wayland. Its compiled
# parts come from a set-up device (scripts/07-harvest-prebuilt.sh).
. "$REPO_DIR/scripts/xp-upstream.sh"
LABWC_CACHE=""
if [ "$OS_MODE" = "xp" ]; then
    PREBUILT="$CACHE_ROOT/prebuilt-$XP_LABEL"
    W4W_BIN="$CACHE_ROOT/$XP_LABEL/w4w-linux-arm64"
    WINE_CACHE="$CACHE_ROOT/wine-install-$XP_LABEL"
    BRIDGE_CACHE="$PREBUILT/bridge"
    LABWC_CACHE="$PREBUILT/labwc-install"
fi
MUPEN_CACHE="$CACHE_ROOT/mupen64plus-$MUPEN_VERSION"
DSPERATE_CACHE="$CACHE_ROOT/dsperate"
MELONDS_SO="$CACHE_ROOT/emulators/libretro/melondsds_libretro.so"
RA_PACKS_DIR="$CACHE_ROOT/emulators/retroarch-packs"

for req in "$ARMBIAN_XZ" "$WIN4WINE_SRC" "$WINE_CACHE" "$W4W_BIN" "$BOX64_DEB"; do
    if [ -z "$req" ] || [ ! -e "$req" ]; then
        echo "Error: missing required open-source build input: $req" >&2
        exit 1
    fi
done

if [ "$OS_MODE" = "xp" ]; then
    for req in "$BRIDGE_CACHE" "$LABWC_CACHE" "$PREBUILT/PATCHES"; do
        [ -e "$req" ] || { echo "Error: missing $req (run scripts/07-harvest-prebuilt.sh)" >&2; exit 1; }
    done
    # Binaries built before a patch changed would silently lack the change
    if [ "$(cat "$PREBUILT/PATCHES")" != "$(cat "$XP_PATCHES"/*.patch | sha256sum)" ]; then
        echo "Error: $XP_PATCHES changed since $PREBUILT was made; run scripts/07-harvest-prebuilt.sh" >&2
        exit 1
    fi
    if [ "$(cat "$MUPEN_CACHE/BUILD" 2>/dev/null)" != "$MUPEN_STAMP" ]; then
        echo "Error: $MUPEN_CACHE is missing or older than the Mupen64Plus build script; run scripts/07-harvest-prebuilt.sh" >&2
        exit 1
    fi
    if [ "$(cat "$DSPERATE_CACHE/BUILD" 2>/dev/null)" != "$DSPERATE_STAMP" ]; then
        echo "Error: $DSPERATE_CACHE is missing or older than the DSperate build script; run scripts/07-harvest-prebuilt.sh" >&2
        exit 1
    fi
fi

BUILD_DIR="$REPO_DIR/work/dist-build"
DIST_DIR="$REPO_DIR/dist"
IMG="$BUILD_DIR/${OUT_NAME}.img"
MNT="$BUILD_DIR/mnt"
mkdir -p "$BUILD_DIR" "$DIST_DIR" "$MNT"

LOOP_DEV=""
cleanup() {
    set +e
    sync
    mountpoint -q "$MNT/boot" && umount "$MNT/boot"
    mountpoint -q "$MNT" && umount "$MNT"
    [ -n "$LOOP_DEV" ] && losetup -d "$LOOP_DEV"
}
trap cleanup EXIT

echo "=== [1/7] Decompressing clean stock Armbian Trixie image -> $IMG ==="
rm -f "$IMG"
xz -dc "$ARMBIAN_XZ" > "$IMG"

echo "=== [2/7] Growing image to 8 GiB and enabling ext4 ea_inode ==="
truncate -s 8G "$IMG"
parted -s "$IMG" resizepart 2 100%
LOOP_DEV="$(losetup --find --show --partscan "$IMG")"
e2fsck -f -y "${LOOP_DEV}p2" || true
resize2fs "${LOOP_DEV}p2"
tune2fs -O ea_inode "${LOOP_DEV}p2"

echo "=== [3/7] Staging RG DS overlay & open-source Win4Wine + prebuilt bridge ==="
mount "${LOOP_DEV}p2" "$MNT"
mount "${LOOP_DEV}p1" "$MNT/boot"

# Copy clean repository overlay (Plymouth NTLDR, Stage 1/2/3 wizards, gamepad, LEDs, touch2mouse, OSK)
rsync -a --chown=root:root --exclude=__pycache__ "$REPO_DIR/overlay/" "$MNT/"
chmod +x "$MNT"/usr/local/bin/* "$MNT"/usr/local/sbin/* 2>/dev/null || true

if [ "$OS_MODE" = "xp" ]; then
    # Mupen64Plus for Crate, as built on a device (scripts/build-mupen64plus.sh)
    mkdir -p "$MNT/opt/rgds/mupen64plus"
    rsync -a --chown=root:root "$MUPEN_CACHE/" "$MNT/opt/rgds/mupen64plus/"
    # and DSperate, the DS emulator (scripts/build-dsperate.sh)
    mkdir -p "$MNT/opt/rgds/dsperate"
    rsync -a --chown=root:root "$DSPERATE_CACHE/" "$MNT/opt/rgds/dsperate/"
    # The desktop's right-click entries
    if command -v i686-w64-mingw32-gcc >/dev/null; then
        "$REPO_DIR/src/rgds-menu/build.sh" "$MNT/usr/local/share/rgds/rgds-menu.dll"
    fi
    [ -f "$MNT/usr/local/share/rgds/rgds-menu.dll" ] ||
        { echo "Error: no rgds-menu.dll; install gcc-mingw-w64-i686" >&2; exit 1; }
fi

# Stage open-source Win4Wine + LGPL Wine + w4w + prebuilt open-source .local/bridge (ZERO Microsoft files!)
STAGE="$MNT/opt/rgds-xp"
mkdir -p "$STAGE/win4wine"
cp -f "$BOX64_DEB" "$STAGE/box64-generic-arm.deb"
if [ "$OS_MODE" = "xp" ]; then
    # From the commit, not the working tree, so that only the patches differ
    git -c safe.directory="$WIN4WINE_SRC" -C "$WIN4WINE_SRC" archive "$XP_BASE" | tar -x -C "$STAGE/win4wine"
    for p in "$XP_PATCHES"/*.patch; do
        patch -p1 --forward --fuzz=0 --no-backup-if-mismatch -d "$STAGE/win4wine" -i "$p"
    done
else
    rsync -a --delete --exclude='.git' --exclude='.local' \
        "$WIN4WINE_SRC/" "$STAGE/win4wine/"
fi
mkdir -p "$STAGE/win4wine/.local/bin" "$STAGE/win4wine/.local/wine-install"
cp -f "$W4W_BIN" "$STAGE/win4wine/.local/bin/w4w"
chmod 755 "$STAGE/win4wine/.local/bin/w4w"
rsync -a --delete "$WINE_CACHE/" "$STAGE/win4wine/.local/wine-install/"
# Overlay native 32-bit ARGB Aero Glass Wine 11.0 DLLs when building --os win7
if [ "$OS_MODE" = "win7" ] && [ -d "$WINE_AERO_BUILD/dlls" ]; then
    echo "  -> Overlaying native 32-bit ARGB Aero Wine 11.0 DLLs (dwmapi, uxtheme, winex11)..."
    for f in dwmapi/x86_64-windows/dwmapi.dll uxtheme/x86_64-windows/uxtheme.dll winex11.drv/x86_64-windows/winex11.drv; do
        [ -f "$WINE_AERO_BUILD/dlls/$f" ] && cp -f "$WINE_AERO_BUILD/dlls/$f" "$STAGE/win4wine/.local/wine-install/lib/wine/x86_64-windows/"
    done
    for f in dwmapi/i386-windows/dwmapi.dll uxtheme/i386-windows/uxtheme.dll winex11.drv/i386-windows/winex11.drv; do
        [ -f "$WINE_AERO_BUILD/dlls/$f" ] && cp -f "$WINE_AERO_BUILD/dlls/$f" "$STAGE/win4wine/.local/wine-install/lib/wine/i386-windows/"
    done
    [ -f "$WINE_AERO_BUILD/dlls/winex11.drv/winex11.so" ] && \
        cp -f "$WINE_AERO_BUILD/dlls/winex11.drv/winex11.so" "$STAGE/win4wine/.local/wine-install/lib/wine/x86_64-unix/"
fi
if [ -d "$BRIDGE_CACHE" ]; then
    mkdir -p "$STAGE/win4wine/.local/bridge"
    rsync -a --delete "$BRIDGE_CACHE/" "$STAGE/win4wine/.local/bridge/"
    if [ "$OS_MODE" = "win7" ] && [ -d "$BRIDGE_WIN7_EXTRA" ]; then
        cp -f "$BRIDGE_WIN7_EXTRA"/* "$STAGE/win4wine/.local/bridge/" 2>/dev/null || true
    fi
    if [ -x "$STAGE/win4wine/bridge-wm/build.sh" ]; then
        "$STAGE/win4wine/bridge-wm/build.sh" --state > "$STAGE/win4wine/.local/bridge/win4wine-sources" || true
    fi
fi
if [ -n "$LABWC_CACHE" ]; then
    rsync -a --delete --chown=root:root "$LABWC_CACHE/" "$STAGE/win4wine/.local/labwc-install/"
fi
if [ -f "$MELONDS_SO" ]; then
    mkdir -p "$MNT/etc/skel/.config/retroarch/cores"
    install -m 755 "$MELONDS_SO" "$MNT/etc/skel/.config/retroarch/cores/melondsds_libretro.so"
fi
mkdir -p "$MNT/etc/skel/ROMs"/{NDS,N64,GBA,GBC,GB,SNES,NES,Genesis}
if [ -d "$RA_PACKS_DIR" ]; then
    mkdir -p "$MNT/opt/rgds-xp/retroarch-packs"
    cp -f "$RA_PACKS_DIR"/*.zip "$MNT/opt/rgds-xp/retroarch-packs/" 2>/dev/null || true
fi

# Initialize first-boot state machine = stage1 & disable Armbian's text firstrun wizard
mkdir -p "$MNT/var/lib/rgds-setup"
echo "stage1" > "$MNT/var/lib/rgds-setup/state"
echo "$OS_MODE" > "$MNT/var/lib/rgds-setup/os"
rm -f "$MNT/root/.not_logged_in_yet"
# Armbian's stock root password is public, SSH lets root in, and the wizard that
# makes the owner change it was just turned off: lock it (sudo still works)
sed -i 's|^root:[^:]*:|root:!:|' "$MNT/etc/shadow"

# Configure silent boot kernel arguments for Plymouth (Boot 1 NTLDR -> Boot 2+ XP Pro) + cma=64M
# CRITICAL: bootlogo=true & verbosity=0 stop Armbian boot.cmd from injecting splash=verbose!
if [ -f "$MNT/boot/armbianEnv.txt" ]; then
    grep -q "^verbosity=" "$MNT/boot/armbianEnv.txt" && \
        sed -i "s/^verbosity=.*/verbosity=0/" "$MNT/boot/armbianEnv.txt" || \
        echo "verbosity=0" >> "$MNT/boot/armbianEnv.txt"
    grep -q "^bootlogo=" "$MNT/boot/armbianEnv.txt" && \
        sed -i "s/^bootlogo=.*/bootlogo=true/" "$MNT/boot/armbianEnv.txt" || \
        echo "bootlogo=true" >> "$MNT/boot/armbianEnv.txt"
    grep -q "^console=" "$MNT/boot/armbianEnv.txt" && \
        sed -i "s/^console=.*/console=both/" "$MNT/boot/armbianEnv.txt" || \
        echo "console=both" >> "$MNT/boot/armbianEnv.txt"
    EXTRA="quiet splash loglevel=0 logo.nologo vt.global_cursor_default=0 plymouth.ignore-serial-consoles cma=64M"
    if grep -q "^extraargs=" "$MNT/boot/armbianEnv.txt"; then
        sed -i "s|^extraargs=.*|extraargs=${EXTRA}|" "$MNT/boot/armbianEnv.txt"
    else
        echo "extraargs=${EXTRA}" >> "$MNT/boot/armbianEnv.txt"
    fi
fi

sync
cleanup
trap - EXIT

echo "=== [4/7] Installing ARM64 packages, Box64, Plymouth NTLDR, NetworkManager & RetroArch in chroot ==="
"$REPO_DIR/scripts/02-mount-chroot.sh" "$IMG" /bin/bash -c '
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update

# Install Box64 0.4.5
dpkg -i /opt/rgds-xp/box64-generic-arm.deb || apt-get install -f -y
rm -f /opt/rgds-xp/box64-generic-arm.deb

# Install runtime stack (X11, LightDM, PipeWire-ALSA, NetworkManager, Plymouth, Setup Python UI, RetroArch, xfce4-terminal)
apt-get install -y --no-install-recommends \
    ca-certificates curl git xz-utils zstd jq locales parted dosfstools rsync \
    7zip p7zip-full cabextract xvfb xauth xinit \
    xserver-xorg x11-xserver-utils x11-xkb-utils xinput x11-utils xterm \
    lightdm lightdm-gtk-greeter liblightdm-gobject-1-0 \
    polkitd pkexec libpam-systemd udisks2 avahi-daemon libnss-myhostname \
    network-manager \
    pipewire pipewire-pulse pipewire-alsa wireplumber alsa-utils \
    gvfs gvfs-backends gvfs-fuse smbclient samba gnome-keyring libpam-gnome-keyring \
    cups cups-client printer-driver-cups-pdf system-config-printer \
    plymouth plymouth-themes console-setup-linux \
    python3 python3-pil python3-evdev ffmpeg \
    libx11-6 libxext6 libxrender1 libxrandr2 libxi6 libxcursor1 libxinerama1 libxcomposite1 libxfixes3 \
    libfreetype6 libfontconfig1 libgnutls30t64 libgl1 libegl1 libasound2t64 libpulse0 libdbus-1-3 libudev1 libcups2t64 libunwind8 \
    libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 \
    gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-ugly gstreamer1.0-libav \
    swayidle wlopm \
    libxcb1 libxcb-composite0 libxcb-damage0 libxcb-shape0 libxcb-xtest0 libxcb-randr0 \
    libxcb-present0 libxcb-render0 libxcb-xfixes0 libwayland-client0 libxkbcommon0 \
    libglib2.0-0 libgdk-pixbuf-2.0-0 libcairo2 libpango-1.0-0 libpangocairo-1.0-0 librsvg2-common \
    xfce4-terminal mousepad chromium \
    retroarch retroarch-assets libretro-core-info \
    libretro-desmume libretro-mgba libretro-snes9x libretro-gambatte libretro-genesisplusgx libretro-nestopia

if [ "$(cat /var/lib/rgds-setup/os)" = "xp" ]; then
    # Everything setup.sh would otherwise download at first boot, and
    # what the prebuilt Wayland compositor loads
    xp_packages="git ca-certificates curl xz-utils
        libx11-6 libxext6 libxrender1 libxrandr2 libxi6 libxcursor1 libxinerama1 libxcomposite1 libxfixes3
        libfreetype6 libfontconfig1 libgnutls30t64 libgl1 libegl1 libasound2t64 libpulse0 libdbus-1-3 libudev1 libcups2t64
        libunwind8 libgstreamer1.0-0 libgstreamer-plugins-base1.0-0
        gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav
        cabextract xvfb xauth xserver-xorg x11-xserver-utils x11-xkb-utils xinput xterm
        swayidle wlopm
        libxcb1 libxcb-composite0 libxcb-damage0 libxcb-shape0 libxcb-xtest0 libxcb-randr0
        libxcb-present0 libxcb-render0 libxcb-xfixes0 libwayland-client0 libxkbcommon0
        libglib2.0-0t64 libgdk-pixbuf-2.0-0 libcairo2 libpango-1.0-0 libpangocairo-1.0-0 librsvg2-common
        avahi-daemon udisks2 polkitd pkexec libpam-systemd libnss-myhostname
        gvfs gvfs-backends gvfs-fuse smbclient samba gnome-keyring libpam-gnome-keyring
        cups cups-client printer-driver-cups-pdf system-config-printer locales
        lightdm lightdm-gtk-greeter liblightdm-gobject-1-0 p7zip-full pipewire pipewire-pulse wireplumber
        xwayland wlr-randr libegl-mesa0 libgl1-mesa-dri libgbm1 libgles2 libinput10 libseat1 libdrm2
        libliftoff0 libdisplay-info2 libpixman-1-0 libpng16-16t64 librsvg2-2 libxml2 libatomic1 libwayland-server0
        libxcb-dri3-0 libxcb-errors0 libxcb-ewmh2 libxcb-icccm4 libxcb-render-util0 libxcb-res0 libxcb-shm0 libxcb-xinput0
        python3-pygame xdotool libsdl2-2.0-0 libglu1-mesa libsamplerate0 libspeexdsp1 zlib1g"
    apt-get install -y --no-install-recommends $xp_packages
    # Under either name: dpkg-query fails for the one that does not exist, which
    # is no failure here
    for p in $xp_packages; do
        found=$(dpkg-query -W -f="\${Status}\n" "$p" "${p}t64" 2>/dev/null || true)
        case $found in
            *"install ok installed"*) ;;
            *) echo "missing package: $p"; exit 1 ;;
        esac
    done
fi

# Symlink system libretro cores into /etc/skel/.config/retroarch/cores
mkdir -p /etc/skel/.config/retroarch/cores
for so in /usr/lib/aarch64-linux-gnu/libretro/*_libretro.so; do
    [ -f "$so" ] && ln -sf "$so" "/etc/skel/.config/retroarch/cores/$(basename "$so")"
done
# Unpack full official Libretro frontend assets, GLSL shaders, RDB databases & external controller autoconfigs
if [ -d /opt/rgds-xp/retroarch-packs ]; then
    if [ -f /opt/rgds-xp/retroarch-packs/assets.zip ]; then
        mkdir -p /usr/share/libretro/assets
        7z x -y -o/usr/share/libretro/assets /opt/rgds-xp/retroarch-packs/assets.zip >/dev/null || true
    fi
    if [ -f /opt/rgds-xp/retroarch-packs/shaders_glsl.zip ]; then
        mkdir -p /usr/share/libretro/shaders/shaders_glsl
        7z x -y -o/usr/share/libretro/shaders/shaders_glsl /opt/rgds-xp/retroarch-packs/shaders_glsl.zip >/dev/null || true
    fi
    if [ -f /opt/rgds-xp/retroarch-packs/database-rdb.zip ]; then
        mkdir -p /usr/share/libretro/database/rdb
        7z x -y -o/usr/share/libretro/database/rdb /opt/rgds-xp/retroarch-packs/database-rdb.zip >/dev/null || true
    fi
    if [ -f /opt/rgds-xp/retroarch-packs/autoconfig.zip ]; then
        mkdir -p /etc/skel/.config/retroarch/autoconfig
        7z x -aos -o/etc/skel/.config/retroarch/autoconfig /opt/rgds-xp/retroarch-packs/autoconfig.zip >/dev/null || true
    fi
    rm -rf /opt/rgds-xp/retroarch-packs
fi
for d in /usr/share/applications/com.libretro.RetroArch.desktop /usr/share/applications/retroarch.desktop; do
    [ -f "$d" ] && sed -i "s|^Exec=retroarch|Exec=/usr/local/bin/rgds-retroarch|" "$d"
done

# Configure Plymouth default Boot 1 theme = clean-room rgds-ntldr & rebuild initramfs
if command -v plymouth-set-default-theme >/dev/null 2>&1; then
    plymouth-set-default-theme -R rgds-ntldr || true
fi

# Switch netplan from networkd -> NetworkManager cleanly
if ls /etc/netplan/*.yaml >/dev/null 2>&1; then
    sed -i "s/renderer:[[:space:]]*networkd/renderer: NetworkManager/g" /etc/netplan/*.yaml
fi
rm -f /etc/netplan/armbian.yaml

# Tune zram to zstd 100%
if [ -f /etc/default/armbian-zram-config ]; then
    sed -i "s/^#*SWAP_ALGORITHM=.*/SWAP_ALGORITHM=zstd/" /etc/default/armbian-zram-config
    sed -i "s/^#*ZRAM_PERCENTAGE=.*/ZRAM_PERCENTAGE=100/" /etc/default/armbian-zram-config
fi

# Enable RG DS services + Stage 1 First-Boot Wizard (LightDM enabled automatically at end of Stage 3!)
systemctl enable NetworkManager.service rgds-touch2mouse.service rgds-gamepad.service rgds-audio-init.service rgds-leds.service rgds-firstboot.service
# The RK817 battery shim, for XP and Windows 7 alike (see its source). The
# compiler goes again unless the image had it already.
had_gcc=$(command -v gcc || true)
apt-get install -y --no-install-recommends gcc libc6-dev
gcc -shared -fPIC -O2 -o /usr/local/lib/librgds-power.so /usr/local/src/librgds-power.c -ldl
if [ -z "$had_gcc" ] && [ "$(cat /var/lib/rgds-setup/os 2>/dev/null || echo xp)" != "win7" ]; then
    apt-get purge -y gcc libc6-dev
    apt-get autoremove -y
fi
if [ "$(cat /var/lib/rgds-setup/os 2>/dev/null || echo xp)" = "win7" ]; then
    # Build ARM64 RK817 battery bridge + native Aero frames, supervisor & first-logon w7-splash inside chroot
    apt-get install -y --no-install-recommends gcc libc6-dev pkg-config \
        libxcb1-dev libxcb-composite0-dev libxcb-damage0-dev libxcb-present-dev \
        libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxcb-randr0-dev \
        libglib2.0-dev libpango1.0-dev libcairo2-dev libgdk-pixbuf-2.0-dev libx11-dev libxcursor-dev
    W4W=/opt/rgds-xp/win4wine
    if [ -f "$W4W/bridge-wm/frames.c" ]; then
        gcc -O2 -o "$W4W/.local/bridge/frames" "$W4W/bridge-wm/frames.c" \
            $(pkg-config --cflags --libs xcb xcb-composite xcb-damage xcb-present xcb-render xcb-shape xcb-xfixes) -lm
    fi
    if [ -f "$W4W/session/supervisor.c" ]; then
        # Play the Windows 7 logon chime when taskbar maps, count 15s for desktop/Aero
        # to finish settling, then cleanly dismiss the Welcome / Preparing screen!
        python3 - "$W4W/session/supervisor.c" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
needle = """                hide_welcome();
                if (attempt == 1)
                    play_logon_sound();"""
patch = """                if (attempt == 1)
                    play_logon_sound();
                sleep_seconds(15);
                hide_welcome();"""
if needle in s and "sleep_seconds(15);" not in s:
    open(p, "w").write(s.replace(needle, patch, 1))
PYEOF
        gcc -O2 -I"$W4W/session" -o "$W4W/.local/bridge/supervisor" \
            "$W4W/session/supervisor.c" "$W4W/session/screen.c" \
            "$W4W/session/dpi.c" "$W4W/session/logoff.c" "$W4W/session/xsettings.c" \
            "$W4W/session/shells.c" "$W4W/session/prefix-update.c" "$W4W/session/w4w.c" \
            $(pkg-config --cflags --libs xcb xcb-randr glib-2.0) -lm
    fi
    if [ -f "$W4W/greeter/w7-splash.c" ]; then
        python3 - "$W4W/greeter/w7-splash.c" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
needle = "return res_string(winlogon, word == SPLASH_LOGON ? 1002 : 1003);"
patch = """if (word == SPLASH_LOGON) {
        const char *home = g_get_home_dir();
        if (home) {
            char *flag = g_build_filename(home, ".config", "win4wine", ".first-logon", NULL);
            if (g_file_test(flag, G_FILE_TEST_EXISTS)) {
                unlink(flag);
                g_free(flag);
                return g_strdup("Preparing your desktop...");
            }
            g_free(flag);
        }
    }
    return res_string(winlogon, word == SPLASH_LOGON ? 1002 : 1003);"""
if needle in s and ".first-logon" not in s:
    open(p, "w").write(s.replace(needle, patch, 1))
PYEOF
        gcc -O2 -I"$W4W/greeter" -I"$W4W/session" -o "$W4W/.local/bridge/w7-splash" \
            "$W4W/greeter/w7-splash.c" "$W4W/greeter/w7logon.c" "$W4W/greeter/pixbuf.c" \
            "$W4W/greeter/welcome.c" "$W4W/greeter/res.c" "$W4W/greeter/xwin.c" "$W4W/greeter/splash.c" \
            $(pkg-config --cflags --libs pangocairo gdk-pixbuf-2.0 x11 xcursor) -ldl -lm
    fi
    apt-get purge -y gcc libc6-dev pkg-config "libxcb*-dev" libglib2.0-dev libpango1.0-dev libcairo2-dev libgdk-pixbuf-2.0-dev libx11-dev libxcursor-dev || true
    apt-get autoremove -y || true
    systemctl disable rgds-bootmgr.service 2>/dev/null || true
else
    systemctl enable rgds-bootmgr.service 2>/dev/null || true
fi
systemctl disable lightdm.service rgds-pad2key.service systemd-networkd.service systemd-networkd-wait-online.service avahi-daemon.service cups.service rsyslog.service cron.service 2>/dev/null || true

# Clean caches & machine-specific IDs for safe public distribution
apt-get clean
rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/* /var/log/*.log /var/log/apt/*
rm -f /etc/ssh/ssh_host_* /root/.bash_history /root/.ssh/authorized_keys
truncate -s 0 /etc/machine-id
# Last: the audit below refuses an image whose setup stopped before this line
touch /var/lib/rgds-setup/chroot-complete
'

echo "=== [5/7] Running strict legal & privacy audit on built image ==="
LOOP_DEV="$(losetup --find --show --partscan "$IMG")"
mount "${LOOP_DEV}p2" "$MNT"
mount "${LOOP_DEV}p1" "$MNT/boot"
trap cleanup EXIT

BAD=0
# 0. The setup inside the image ran to its end. Do not trust the exit status alone:
#    a build once carried on after it had stopped halfway.
if [ -f "$MNT/var/lib/rgds-setup/chroot-complete" ]; then
    rm -f "$MNT/var/lib/rgds-setup/chroot-complete"
else
    echo "AUDIT FAIL: the setup inside the image stopped early; see the messages under [4/7]" >&2; BAD=1
fi
# 1. Zero Microsoft ISOs or extracted XP binaries (excluding upstream LGPL Wine stubs in wine-install/)
if find "$MNT" -path "$MNT/opt/rgds-xp/win4wine/.local/wine-install" -prune -o \
    \( -iname "*.iso" -o -iname "ntoskrnl.exe" -o -iname "winntbbu.dll" -o -iname "title.wma" -o -iname "xp-explorer.exe" \) -print | grep -q .; then
    echo "AUDIT FAIL: Microsoft files found inside distributable image!" >&2
    BAD=1
fi
if [ -d "$MNT/opt/rgds-xp/win4wine/.local/assets" ] || [ -d "$MNT/opt/rgds-xp/win4wine/.local/shared" ] || [ -d "$MNT/opt/rgds-xp/win4wine/.local/shells" ]; then
    echo "AUDIT FAIL: Pre-extracted XP prefix/assets found inside image!" >&2
    BAD=1
fi
# 2. Zero proprietary DraStic binaries
if find "$MNT" -iname "drastic" | grep -q .; then
    echo "AUDIT FAIL: Proprietary DraStic binary found inside distributable image!" >&2
    BAD=1
fi
# 3. Zero personal Wi-Fi creds, SSH keys, or user home directories
if ls "$MNT/home/" 2>/dev/null | grep -q . || [ -f "$MNT/etc/netplan/armbian.yaml" ] || ls "$MNT/etc/NetworkManager/system-connections/"* 2>/dev/null | grep -q .; then
    echo "AUDIT FAIL: Personal user data or Wi-Fi credentials found inside image!" >&2
    BAD=1
fi
grep -q '^root:!:' "$MNT/etc/shadow" || { echo "AUDIT FAIL: root has a password" >&2; BAD=1; }
# 4. Verify Stage 1 state & Plymouth NTLDR theme are installed
[ "$(cat "$MNT/var/lib/rgds-setup/state" 2>/dev/null)" = "stage1" ] || { echo "AUDIT FAIL: state != stage1" >&2; BAD=1; }
[ -f "$MNT/usr/share/plymouth/themes/rgds-ntldr/rgds-ntldr.plymouth" ] || { echo "AUDIT FAIL: rgds-ntldr missing" >&2; BAD=1; }
[ -f "$MNT/opt/rgds-xp/win4wine/.local/bridge/xp-greeter" ] || { echo "AUDIT FAIL: prebuilt xp-greeter missing" >&2; BAD=1; }

if [ "$OS_MODE" = "xp" ] && [ ! -x "$MNT/opt/rgds/mupen64plus/bin/mupen64plus" ]; then
    echo "AUDIT FAIL: Mupen64Plus missing" >&2; BAD=1
fi
if [ "$OS_MODE" = "xp" ] && [ ! -x "$MNT/opt/rgds/dsperate/dsperate" ]; then
    echo "AUDIT FAIL: DSperate missing" >&2; BAD=1
fi

if [ "$BAD" -ne 0 ]; then
    exit 1
fi
echo "AUDIT PASSED: 0 Microsoft files, 0 proprietary binaries, 0 credentials, Stage 1 + Plymouth NTLDR verified!"

# Zero-fill free space for ultra-small .img.xz compression!
echo "=== [6/7] Zeroing free space & unmounting ==="
dd if=/dev/zero of="$MNT/.zerofile" bs=4M status=none 2>/dev/null || true
rm -f "$MNT/.zerofile"
sync
cleanup
trap - EXIT

echo "=== [7/7] Compressing final distributable image -> $DIST_DIR/${OUT_NAME}.img.xz ==="
xz -T0 -6 -c "$IMG" > "$DIST_DIR/${OUT_NAME}.img.xz"
(cd "$DIST_DIR" && sha256sum "${OUT_NAME}.img.xz" > "${OUT_NAME}.img.xz.sha256")
ls -lh "$DIST_DIR/${OUT_NAME}.img.xz" "$DIST_DIR/${OUT_NAME}.img.xz.sha256"
echo "SUCCESS! Distributable BYO-ISO image ready at: $DIST_DIR/${OUT_NAME}.img.xz"
