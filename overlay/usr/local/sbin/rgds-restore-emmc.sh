#!/usr/bin/env bash
# Safely restores a compressed raw backup of the Anbernic RG DS internal 32 GB eMMC (/dev/mmcblk0).
# MUST be run while booted from MicroSD (/dev/mmcblk1), NOT from eMMC!
#
# Usage: sudo /usr/local/sbin/rgds-restore-emmc.sh <backup.img.zst | backup.img> [--yes]
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run with sudo." >&2
    exit 1
fi

BACKUP="${1:-}"
AUTO_YES="${2:-}"
TARGET="/dev/mmcblk0"

if [ -z "$BACKUP" ] || [ ! -f "$BACKUP" ]; then
    echo "Usage: sudo $0 <path-to-rgds-emmc-backup.img.zst|img> [--yes]" >&2
    exit 1
fi

if [ ! -b "$TARGET" ]; then
    echo "Error: internal eMMC device $TARGET not found." >&2
    exit 1
fi

ROOT_DEV="$(findmnt -n -o SOURCE / || true)"
if [[ "$ROOT_DEV" == ${TARGET}* ]]; then
    echo "REFUSING TO RUN: root filesystem ($ROOT_DEV) is currently running from $TARGET!" >&2
    echo "Boot from a MicroSD card before restoring internal eMMC." >&2
    exit 1
fi

if [ -f "${BACKUP}.sha256" ]; then
    echo "[1/3] Verifying SHA-256 checksum of $BACKUP..."
    (cd "$(dirname "$BACKUP")" && sha256sum -c "$(basename "${BACKUP}.sha256")")
else
    echo "[1/3] No .sha256 sidecar found; skipping checksum verification."
fi

if [ "$AUTO_YES" != "--yes" ]; then
    echo
    echo "WARNING: This will COMPLETELY OVERWRITE $TARGET (internal 32 GB eMMC) with:"
    echo "  $BACKUP"
    read -r -p "Type RESTORE to continue: " confirm
    [ "$confirm" = "RESTORE" ] || { echo "Aborted."; exit 1; }
fi

echo "[2/3] Unmounting any mounted partitions on $TARGET..."
for p in "${TARGET}"p*; do
    [ -b "$p" ] && umount "$p" 2>/dev/null || true
done

echo "[3/3] Writing backup to $TARGET..."
if [[ "$BACKUP" == *.zst ]]; then
    zstd -dc "$BACKUP" | dd of="$TARGET" bs=4M conv=fsync status=progress
elif [[ "$BACKUP" == *.xz ]]; then
    xz -dc "$BACKUP" | dd of="$TARGET" bs=4M conv=fsync status=progress
else
    dd if="$BACKUP" of="$TARGET" bs=4M conv=fsync status=progress
fi

sync
sync
partprobe "$TARGET" 2>/dev/null || true
echo "Done! Internal eMMC ($TARGET) has been restored cleanly. Power off or remove MicroSD to boot stock eMMC."
