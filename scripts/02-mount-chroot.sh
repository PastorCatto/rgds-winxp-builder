#!/usr/bin/env bash
# Loop-mounts an Armbian ARM64 .img and opens a clean qemu-aarch64-static chroot.
# Usage: sudo ./scripts/02-mount-chroot.sh images/<armbian.img> [optional-command...]
set -euo pipefail

export PATH="$PATH:/usr/sbin:/sbin"

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run with sudo." >&2
    exit 1
fi

IMG="${1:-}"
if [ -z "$IMG" ] || [ ! -f "$IMG" ]; then
    echo "Usage: sudo $0 <path-to-armbian.img> [command...]" >&2
    exit 1
fi
shift || true

if ! command -v qemu-aarch64-static >/dev/null 2>&1; then
    echo "Error: qemu-aarch64-static not found. Run ./scripts/00-check-host.sh first." >&2
    exit 1
fi

WORKDIR="$(cd "$(dirname "$0")/.." && pwd)/work/chroot"
MNT="$WORKDIR/mnt"
mkdir -p "$MNT"

LOOP_DEV=""
RESOLV_BAK=""
cleanup() {
    set +e
    sync
    if [ -n "$RESOLV_BAK" ] && { [ -e "$RESOLV_BAK" ] || [ -L "$RESOLV_BAK" ]; }; then
        mv "$RESOLV_BAK" "$MNT/etc/resolv.conf"
    fi
    rm -f "$MNT/usr/bin/qemu-aarch64-static"
    for mp in dev/pts dev proc sys run; do
        mountpoint -q "$MNT/$mp" && umount -lf "$MNT/$mp"
    done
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

# Bind virtual filesystems
mount --bind /dev "$MNT/dev"
mount --bind /dev/pts "$MNT/dev/pts"
mount -t proc proc "$MNT/proc"
mount -t sysfs sys "$MNT/sys"
mount -t tmpfs tmpfs "$MNT/run"

# Copy qemu binary & temporarily inject host DNS for apt inside chroot
cp "$(command -v qemu-aarch64-static)" "$MNT/usr/bin/qemu-aarch64-static"
if [ -L "$MNT/etc/resolv.conf" ] || [ -f "$MNT/etc/resolv.conf" ]; then
    RESOLV_BAK="$WORKDIR/resolv.conf.bak"
    mv "$MNT/etc/resolv.conf" "$RESOLV_BAK"
fi
cp /etc/resolv.conf "$MNT/etc/resolv.conf"

if [ "$#" -gt 0 ]; then
    chroot "$MNT" /usr/bin/env -i \
        HOME=/root TERM="$TERM" PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
        "$@"
else
    echo "Entering ARM64 chroot for $IMG (exit to unmount cleanly)..."
    chroot "$MNT" /usr/bin/env -i \
        HOME=/root TERM="$TERM" PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
        /bin/bash --login
fi
