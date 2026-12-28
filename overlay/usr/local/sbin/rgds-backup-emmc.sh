#!/usr/bin/env bash
# Safely dumps a compressed raw backup of the RG DS internal eMMC before modifying it.
# Usage:
#   sudo rgds-backup-emmc.sh /path/to/rgds-emmc-stock.img.zst
#   (Or stream directly to your PC over SSH:
#    ssh root@rgds "dd if=/dev/mmcblk0 bs=4M status=progress | zstd -T0 -3" > rgds-emmc-stock.img.zst)
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run as root (sudo)." >&2
    exit 1
fi

OUT_FILE="${1:-}"
if [ -z "$OUT_FILE" ]; then
    echo "Usage: sudo $0 <output-file.img.zst>" >&2
    exit 1
fi

# Detect internal eMMC by checking /sys/block/mmcblk*/device/type == MMC
EMMC_DEV=""
for mmc in /sys/block/mmcblk*; do
    [ -d "$mmc" ] || continue
    if [ "$(cat "$mmc/device/type" 2>/dev/null || true)" = "MMC" ]; then
        EMMC_DEV="/dev/$(basename "$mmc")"
        break
    fi
done

if [ -z "$EMMC_DEV" ]; then
    echo "Error: could not find an internal MMC (eMMC) block device." >&2
    lsblk -o NAME,SIZE,TYPE,MOUNTPOINT
    exit 1
fi

ROOT_SRC="$(findmnt -no SOURCE /)"
if [[ "$ROOT_SRC" == "$EMMC_DEV"* ]]; then
    echo "Error: refusing to live-dump $EMMC_DEV while booted from it! Boot from MicroSD first." >&2
    exit 1
fi

echo "Found internal eMMC: $EMMC_DEV ($(lsblk -ndo SIZE "$EMMC_DEV"))"
echo "Writing zstd-compressed raw backup to: $OUT_FILE"
echo "Note: also preserves factory vendor_storage / MAC / serial partitions."

dd if="$EMMC_DEV" bs=4M status=progress | zstd -T0 -3 -o "$OUT_FILE"
sync
echo "Backup complete: $(ls -lh "$OUT_FILE")"
