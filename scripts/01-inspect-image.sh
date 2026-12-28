#!/usr/bin/env bash
# Inspects an Armbian .img (or .img.xz) for Anbernic RG DS:
#   - Partition layout & filesystem types
#   - Rockchip bootloader gap & signatures
#   - /boot/armbianEnv.txt, kernel config (page size), and DTB decompilation
set -euo pipefail

export PATH="$PATH:/usr/sbin:/sbin"

IMG="${1:-}"
if [ -z "$IMG" ] || [ ! -f "$IMG" ]; then
    echo "Usage: sudo $0 <path-to-armbian.img>" >&2
    echo "(If compressed as .img.xz, decompress first with: xz -dk <file>.img.xz)" >&2
    exit 1
fi

if [[ "$IMG" == *.xz ]]; then
    echo "Image is .xz compressed. Decompressing copy with xz -dk first..."
    xz -dk "$IMG"
    IMG="${IMG%.xz}"
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run with sudo so losetup/mount can inspect partitions." >&2
    exit 1
fi

WORKDIR="$(cd "$(dirname "$0")/.." && pwd)/work/inspect"
MNT="$WORKDIR/mnt"
mkdir -p "$MNT"

LOOP_DEV=""
cleanup() {
    umount -R "$MNT" 2>/dev/null || true
    if [ -n "$LOOP_DEV" ]; then
        losetup -d "$LOOP_DEV" 2>/dev/null || true
    fi
}
trap cleanup EXIT

echo "=== [1] Partition Table ($IMG) ==="
sfdisk -l "$IMG"
echo

echo "=== [2] Checking Rockchip Bootloader Gap ==="
# Rockchip RK3568 idbloader sits at sector 64 (offset 32768 = 0x8000, magic RKNS / 0x3b8cdc3b)
# u-boot.itb FIT image typically sits at sector 16384 (offset 8388608 = 0x800000, FDT magic d00dfeed)
printf "  Sector 64 (idbloader) header:   "
dd if="$IMG" bs=512 skip=64 count=1 status=none | head -c 16 | od -An -tx1 | tr -d '\n'
echo
printf "  Sector 16384 (u-boot) header:   "
dd if="$IMG" bs=512 skip=16384 count=1 status=none | head -c 16 | od -An -tx1 | tr -d '\n'
echo
echo

LOOP_DEV="$(losetup --find --show --partscan "$IMG")"
echo "Attached loop device: $LOOP_DEV"
lsblk -o NAME,SIZE,FSTYPE,LABEL,UUID "$LOOP_DEV"
echo

# Mount root partition (usually p1 on Armbian single-partition images, or p2 if separate boot)
ROOT_PART=""
BOOT_PART=""
if [ -b "${LOOP_DEV}p2" ]; then
    BOOT_PART="${LOOP_DEV}p1"
    ROOT_PART="${LOOP_DEV}p2"
elif [ -b "${LOOP_DEV}p1" ]; then
    ROOT_PART="${LOOP_DEV}p1"
else
    echo "Error: no partitions found on $LOOP_DEV." >&2
    exit 1
fi

mount -o ro "$ROOT_PART" "$MNT"
if [ -n "$BOOT_PART" ]; then
    mount -o ro "$BOOT_PART" "$MNT/boot"
fi

echo "=== [3] OS Release & Boot Config ==="
cat "$MNT/etc/os-release" 2>/dev/null | grep -E '^(PRETTY_NAME|VERSION_CODENAME)=' || true
echo "--- /boot/armbianEnv.txt ---"
cat "$MNT/boot/armbianEnv.txt" 2>/dev/null || echo "(not found)"
echo

echo "=== [4] Kernel Page Size & Config Checks ==="
KCFG="$(ls "$MNT"/boot/config-* 2>/dev/null | head -n1 || true)"
if [ -n "$KCFG" ]; then
    echo "Config: $(basename "$KCFG")"
    grep -E '^CONFIG_ARM64_(4K|16K|64K)_PAGES|^CONFIG_ZRAM|^CONFIG_BINFMT_MISC|^CONFIG_DRM_PANEL|^CONFIG_TOUCHSCREEN_' "$KCFG" | head -n 40 || true
else
    echo "(kernel config not found in /boot)"
fi
echo

echo "=== [5] Locating & Decompiling RG DS Device Tree (.dtb) ==="
DTB_PATH="$(find "$MNT/boot" -name '*rg-ds*.dtb' -o -name '*rgds*.dtb' 2>/dev/null | head -n1 || true)"
if [ -n "$DTB_PATH" ]; then
    echo "Found DTB: $DTB_PATH"
    if command -v dtc >/dev/null 2>&1; then
        DTS_OUT="$WORKDIR/rg-ds-decompiled.dts"
        dtc -I dtb -O dts -o "$DTS_OUT" "$DTB_PATH" 2>/dev/null
        echo "Decompiled DTB saved to: $DTS_OUT"
        echo "--- I2C / Touchscreen / DSI / sdhci snippets ---"
        grep -nE 'fe5c0000|fe5e0000|touch|dsi|sdhci|mmc' "$DTS_OUT" | head -n 40 || true
    else
        echo "Install device-tree-compiler (dtc) to auto-decompile $DTB_PATH."
    fi
else
    echo "Warning: no *rg-ds*.dtb found under /boot. Listing available rk3568 DTBs:"
    find "$MNT/boot" -name '*rk3568*.dtb' 2>/dev/null | head -n 20 || true
fi
