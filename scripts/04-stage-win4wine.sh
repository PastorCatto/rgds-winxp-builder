#!/usr/bin/env bash
# Stage 3 host-side staging script:
#   - Installs Box64 0.4.5 (box64-generic-arm) into the Armbian ARM64 image
#   - Copies win4wine v0.21.0 + prebuilt Wine 11.0 (amd64) + w4w (arm64) + WindowsXPSP3.iso
#     into /opt/rgds-xp inside the image so on-device setup needs minimal/no huge downloads
#   - Pre-installs the exact Debian 13 (Trixie) ARM64 runtime & build packages needed by
#     win4wine (bridge-wm + greeter + Wayland labwc/wlroots)
#
# Usage: sudo ./scripts/04-stage-win4wine.sh images/<armbian.img>
set -euo pipefail

export PATH="$PATH:/usr/sbin:/sbin"

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run with sudo." >&2
    exit 1
fi

IMG="${1:-}"
if [ -z "$IMG" ] || [ ! -f "$IMG" ]; then
    echo "Usage: sudo $0 <path-to-armbian.img>" >&2
    exit 1
fi

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WIN4WINE_SRC="$ROOT_DIR/third_party/win4wine"
WINE_CACHE="$ROOT_DIR/work/cache/wine-install"
W4W_BIN="$ROOT_DIR/work/cache/win4wine-v0.21.0/w4w-linux-arm64"
BOX64_DEB="$(ls "$ROOT_DIR"/work/cache/box64/box64-generic-arm_*.deb 2>/dev/null | head -n1 || true)"
XP_ISO="$ROOT_DIR/images/WindowsXPSP3.iso"

for req in "$WIN4WINE_SRC" "$WINE_CACHE" "$W4W_BIN" "$BOX64_DEB" "$XP_ISO"; do
    if [ ! -e "$req" ]; then
        echo "Error: missing required staged asset: $req" >&2
        exit 1
    fi
done

WORKDIR="$ROOT_DIR/work/stage3"
MNT="$WORKDIR/mnt"
mkdir -p "$MNT"

LOOP_DEV=""
cleanup() {
    set +e
    mountpoint -q "$MNT/boot" && umount "$MNT/boot"
    mountpoint -q "$MNT" && umount "$MNT"
    [ -n "$LOOP_DEV" ] && losetup -d "$LOOP_DEV"
}
trap cleanup EXIT

LOOP_DEV="$(losetup --find --show --partscan "$IMG")"
if [ -b "${LOOP_DEV}p2" ]; then
    mount "${LOOP_DEV}p2" "$MNT"
    mount "${LOOP_DEV}p1" "$MNT/boot"
else
    mount "${LOOP_DEV}p1" "$MNT"
fi

echo "[1/4] Staging /opt/rgds-xp and updated RG DS overlay inside image..."
STAGE="$MNT/opt/rgds-xp"
mkdir -p "$STAGE"
cp -f "$BOX64_DEB" "$STAGE/box64-generic-arm.deb"
cp -f "$XP_ISO" "$STAGE/WindowsXPSP3.iso"
rsync -a --delete "$WIN4WINE_SRC/" "$STAGE/win4wine/"
mkdir -p "$STAGE/win4wine/.local/bin" "$STAGE/win4wine/.local/wine-install"
cp -f "$W4W_BIN" "$STAGE/win4wine/.local/bin/w4w"
chmod 755 "$STAGE/win4wine/.local/bin/w4w"
rsync -a --delete "$WINE_CACHE/" "$STAGE/win4wine/.local/wine-install/"

# Sync latest overlay (including calibrated dual-touch udev rules & display scripts)
rsync -a --chown=root:root "$ROOT_DIR/overlay/" "$MNT/"
chmod +x "$MNT"/usr/local/sbin/rgds-*.sh

sync
cleanup
trap - EXIT

echo "[2/4] Installing Box64 0.4.5 and exact Debian 13 win4wine ARM64 packages inside chroot..."
"$ROOT_DIR/scripts/02-mount-chroot.sh" "$IMG" /bin/bash -c '
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update

# Install Box64 0.4.5 (includes /usr/lib/box64-x86_64-linux-gnu/libgcc_s.so.1 etc.)
dpkg -i /opt/rgds-xp/box64-generic-arm.deb || apt-get install -f -y
rm -f /opt/rgds-xp/box64-generic-arm.deb

# Exact Debian 13 (Trixie) runtime + bridge-wm + greeter + labwc/wlroots build deps
apt-get install -y --no-install-recommends \
    git ca-certificates curl xz-utils jq locales \
    build-essential flex bison pkg-config gettext meson ninja-build \
    gcc-mingw-w64-i686 gcc-mingw-w64-x86-64 \
    7zip p7zip-full cabextract xvfb xauth \
    xserver-xorg x11-xserver-utils x11-xkb-utils xinput xterm \
    lightdm lightdm-gtk-greeter liblightdm-gobject-1-0 liblightdm-gobject-dev \
    polkitd pkexec libpam-systemd udisks2 avahi-daemon libnss-myhostname \
    network-manager \
    pipewire pipewire-pulse pipewire-alsa wireplumber \
    gvfs gvfs-backends gvfs-fuse smbclient samba gnome-keyring libpam-gnome-keyring \
    cups cups-client printer-driver-cups-pdf system-config-printer \
    libx11-6 libxext6 libxrender1 libxrandr2 libxi6 libxcursor1 libxinerama1 libxcomposite1 libxfixes3 \
    libfreetype6 libfontconfig1 libgnutls30t64 libgl1 libegl1 libasound2t64 libpulse0 libdbus-1-3 libudev1 libcups2t64 libunwind8 \
    libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 \
    gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-ugly gstreamer1.0-libav \
    libxcb1 libxcb-composite0 libxcb-damage0 libxcb-shape0 libxcb-xtest0 libxcb-randr0 \
    libxcb-present0 libxcb-render0 libxcb-xfixes0 libwayland-client0 libxkbcommon0 \
    libglib2.0-0 libgdk-pixbuf-2.0-0 libcairo2 libpango-1.0-0 libpangocairo-1.0-0 librsvg2-common \
    libxcb1-dev libxcb-composite0-dev libxcb-damage0-dev libxcb-shape0-dev libxcb-xtest0-dev \
    libxcb-randr0-dev libxcb-present-dev libxcb-render0-dev libxcb-xfixes0-dev \
    libxcb-dri3-dev libxcb-ewmh-dev libxcb-icccm4-dev libxcb-render-util0-dev \
    libxcb-res0-dev libxcb-shm0-dev libxcb-xinput-dev \
    libglib2.0-dev libgdk-pixbuf-2.0-dev libcairo2-dev libpango1.0-dev libpam0g-dev \
    libx11-dev libxext-dev libxrender-dev libxrandr-dev libxi-dev libxcursor-dev libxinerama-dev libxcomposite-dev libxfixes-dev \
    wayland-protocols libwayland-dev libxkbcommon-dev libxml2-dev \
    libinput-dev libpixman-1-dev libpng-dev librsvg2-dev \
    libdrm-dev libgbm-dev libegl-dev libgles-dev libseat-dev libdisplay-info-dev \
    libliftoff-dev liblcms2-dev hwdata libsystemd-dev \
    xwayland wlr-randr \
    foot mousepad xfce4-terminal \
    retroarch retroarch-assets libretro-core-info \
    libretro-desmume libretro-mgba libretro-snes9x libretro-gambatte libretro-genesisplusgx libretro-nestopia

# The RK817 battery shim (see its source); build-essential is here to stay.
gcc -shared -fPIC -O2 -o /usr/local/lib/librgds-power.so /usr/local/src/librgds-power.c -ldl

# Samba is started on demand by win4wine only when folders are shared
systemctl disable smbd.service nmbd.service 2>/dev/null || true
# Use NetworkManager (nmcli) so Windows XP Wireless Network Connection & OOBE manage real Wi-Fi
systemctl enable NetworkManager.service 2>/dev/null || true
systemctl disable systemd-networkd.service systemd-networkd-wait-online.service 2>/dev/null || true
if ls /etc/netplan/*.yaml >/dev/null 2>&1; then
    sed -i "s/renderer:[[:space:]]*networkd/renderer: NetworkManager/g" /etc/netplan/*.yaml
fi
systemctl disable rgds-pad2key.service 2>/dev/null || true
systemctl enable rgds-touch2mouse.service rgds-audio-init.service rgds-gamepad.service 2>/dev/null || true
for d in /usr/share/applications/com.libretro.RetroArch.desktop /usr/share/applications/retroarch.desktop; do
    [ -f "$d" ] && sed -i "s|^Exec=retroarch|Exec=/usr/local/bin/rgds-retroarch|" "$d"
done
if [ -f /etc/default/armbian-zram-config ]; then
    sed -i "s/^#*SWAP_ALGORITHM=.*/SWAP_ALGORITHM=zstd/" /etc/default/armbian-zram-config
    sed -i "s/^#*ZRAM_PERCENTAGE=.*/ZRAM_PERCENTAGE=100/" /etc/default/armbian-zram-config
fi
if [ -f /boot/armbianEnv.txt ] && ! grep -q "cma=" /boot/armbianEnv.txt; then
    sed -i "s/^extraargs=.*/& cma=64M/" /boot/armbianEnv.txt || echo "extraargs=cma=64M" >> /boot/armbianEnv.txt
fi
apt-get clean
'

echo "[3/4] Checking Box64 & staged assets inside image..."
"$ROOT_DIR/scripts/02-mount-chroot.sh" "$IMG" /bin/bash -c '
ls -lh /usr/local/bin/box64 /usr/lib/box64-x86_64-linux-gnu/libgcc_s.so.1 /opt/rgds-xp/WindowsXPSP3.iso
df -h /
'

echo "[4/4] Stage 3 staging complete!"
echo "Flash $IMG to MicroSD, boot the RG DS, finish Armbian first-boot user creation, and run:"
echo "  rgds-setup-win4wine.sh"
