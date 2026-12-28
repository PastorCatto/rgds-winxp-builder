#!/usr/bin/env bash
# Stage 1 overlay injector: copies overlay/ into the Armbian .img and installs
# minimal X11 + input diagnostic + zram packages inside the ARM64 chroot.
# Usage: sudo ./scripts/03-apply-stage1-overlay.sh images/<armbian.img>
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
OVERLAY_DIR="$ROOT_DIR/overlay"
WORKDIR="$ROOT_DIR/work/stage1"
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

echo "[1/3] Copying overlay/ files into image rootfs..."
rsync -av --chown=root:root "$OVERLAY_DIR/" "$MNT/"
chmod +x "$MNT"/usr/local/sbin/rgds-*.sh

sync
cleanup
trap - EXIT

echo "[2/3] Installing Stage 1 minimal X11, touch diagnostics, and zram inside ARM64 chroot..."
"$ROOT_DIR/scripts/02-mount-chroot.sh" "$IMG" /bin/bash -c '
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    xserver-xorg-core \
    xserver-xorg-input-libinput \
    xserver-xorg-video-fbdev \
    xinit \
    x11-xserver-utils \
    xinput \
    xterm \
    evtest \
    libinput-tools \
    zram-tools \
    zstd \
    rsync \
    parted
systemctl enable zramswap.service || true
apt-get clean
'

echo "[3/3] Stage 1 complete! Flash $IMG to MicroSD, boot the RG DS, and run: sudo rgds-diag.sh"
