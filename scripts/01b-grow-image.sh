#!/usr/bin/env bash
# Grows a single- or dual-partition Armbian .img file so chroot apt installs
# and /opt/rgds-xp staging have plenty of space.
# Usage: sudo ./scripts/01b-grow-image.sh work/rgds-xp-trixie.img 6G
set -euo pipefail

export PATH="$PATH:/usr/sbin:/sbin"

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run with sudo." >&2
    exit 1
fi

IMG="${1:-}"
NEW_SIZE="${2:-8G}"
if [ -z "$IMG" ] || [ ! -f "$IMG" ]; then
    echo "Usage: sudo $0 <image.img> [size, default 8G]" >&2
    exit 1
fi

echo "Growing $IMG to $NEW_SIZE..."
truncate -s "$NEW_SIZE" "$IMG"

LOOP_DEV=""
cleanup() {
    [ -n "$LOOP_DEV" ] && losetup -d "$LOOP_DEV" 2>/dev/null || true
}
trap cleanup EXIT

LOOP_DEV="$(losetup --find --show --partscan "$IMG")"
if [ -b "${LOOP_DEV}p2" ]; then
    PART_NUM=2
    ROOT_PART="${LOOP_DEV}p2"
else
    PART_NUM=1
    ROOT_PART="${LOOP_DEV}p1"
fi

# Fix GPT backup header if GPT, then resize root partition to 100%
parted -s "$LOOP_DEV" resizepart "$PART_NUM" 100%
partprobe "$LOOP_DEV"
e2fsck -f -y "$ROOT_PART" || true
resize2fs "$ROOT_PART"
tune2fs -O ea_inode "$ROOT_PART"
e2fsck -f -y "$ROOT_PART" || true
echo "Done! Updated layout:"
lsblk -o NAME,SIZE,FSTYPE,LABEL "$LOOP_DEV"
