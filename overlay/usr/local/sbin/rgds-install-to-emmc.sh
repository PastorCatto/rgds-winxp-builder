#!/usr/bin/env bash
# Safe MicroSD -> internal eMMC installer for custom Armbian RG DS image.
# Mirrors Armbian's exact 2-partition layout (FAT32 armbi_boot + ext4 armbi_root)
# plus the Rockchip RK3568 U-Boot area (sectors 64..32767), then updates all UUIDs.
#
# IMPORTANT:
#   1. Always run `rgds-backup-emmc.sh` first so you have a bit-exact stock backup!
#   2. Must be executed while booted from MicroSD (refuses if already booted from eMMC).
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Error: run as root (sudo)." >&2
    exit 1
fi

EMMC_DEV=""
SD_DEV=""
for mmc in /sys/block/mmcblk*; do
    [ -d "$mmc" ] || continue
    dev="/dev/$(basename "$mmc")"
    kind="$(cat "$mmc/device/type" 2>/dev/null || true)"
    case "$kind" in
        MMC) EMMC_DEV="$dev" ;;
        SD)  SD_DEV="$dev" ;;
    esac
done

if [ -z "$EMMC_DEV" ] || [ -z "$SD_DEV" ]; then
    echo "Error: could not identify both SD ($SD_DEV) and eMMC ($EMMC_DEV)." >&2
    lsblk -o NAME,SIZE,TYPE,MOUNTPOINT
    exit 1
fi

ROOT_SRC="$(findmnt -no SOURCE /)"
BOOT_SRC="$(findmnt -no SOURCE /boot || true)"
if [[ "$ROOT_SRC" != "$SD_DEV"* ]]; then
    echo "Error: root filesystem ($ROOT_SRC) is not on MicroSD ($SD_DEV). Boot from MicroSD first." >&2
    exit 1
fi

EMMC_SIZE="$(lsblk -ndo SIZE "$EMMC_DEV")"
echo "=========================================================="
echo "  RG DS Armbian -> Internal eMMC Installer"
echo "=========================================================="
echo "  Source (running SD): $SD_DEV (boot: ${BOOT_SRC:-inline}, root: $ROOT_SRC)"
echo "  Target (eMMC):       $EMMC_DEV ($EMMC_SIZE)"
echo "=========================================================="
echo "WARNING: This will COMPLETELY WIPE $EMMC_DEV (including Android)!"
echo "Make sure you have already backed up $EMMC_DEV with rgds-backup-emmc.sh."
echo
read -r -p "Type 'YES-WIPE-EMMC' to continue: " CONFIRM
if [ "$CONFIRM" != "YES-WIPE-EMMC" ]; then
    echo "Aborted."
    exit 1
fi

for part in "${EMMC_DEV}"p*; do
    [ -b "$part" ] || continue
    umount "$part" 2>/dev/null || true
done

echo "[1/6] Copying Rockchip RK3568 U-Boot area (sectors 64..32767) from $SD_DEV -> $EMMC_DEV..."
wipefs -a "$EMMC_DEV"
dd if="$SD_DEV" of="$EMMC_DEV" bs=512 skip=64 seek=64 count=$((32768 - 64)) conv=fsync status=progress

echo "[2/6] Creating Armbian 2-partition table (p1=1G FAT32 boot @32768, p2=ext4 root)..."
sfdisk "$EMMC_DEV" <<'EOF'
label: dos
start=32768, size=2097152, type=ea
start=2129920, type=83
EOF
partprobe "$EMMC_DEV"
udevadm settle

EMMC_BOOT="${EMMC_DEV}p1"
EMMC_ROOT="${EMMC_DEV}p2"

echo "[3/6] Formatting $EMMC_BOOT (FAT32) and $EMMC_ROOT (ext4 with ea_inode for win4wine)..."
mkfs.vfat -F 32 -n "armbi_boot" "$EMMC_BOOT"
mkfs.ext4 -F -O ea_inode -L "armbi_root" "$EMMC_ROOT"

NEW_BOOT_UUID="$(blkid -s UUID -o value "$EMMC_BOOT")"
NEW_ROOT_UUID="$(blkid -s UUID -o value "$EMMC_ROOT")"
echo "  New boot UUID: $NEW_BOOT_UUID"
echo "  New root UUID: $NEW_ROOT_UUID"

MNT="/mnt/rgds-emmc-install"
mkdir -p "$MNT"
cleanup() {
    umount "$MNT/boot" 2>/dev/null || true
    umount "$MNT" 2>/dev/null || true
    rmdir "$MNT" 2>/dev/null || true
}
trap cleanup EXIT

mount "$EMMC_ROOT" "$MNT"
mkdir -p "$MNT/boot"
mount "$EMMC_BOOT" "$MNT/boot"

echo "[4/6] Syncing /boot to $EMMC_BOOT..."
rsync -rtv --modify-window=1 /boot/ "$MNT/boot/"

echo "[5/6] Syncing root filesystem to $EMMC_ROOT..."
rsync -aHAX --numeric-ids --info=progress2 \
    --exclude='/boot/*' \
    --exclude='/dev/*' \
    --exclude='/proc/*' \
    --exclude='/sys/*' \
    --exclude='/tmp/*' \
    --exclude='/run/*' \
    --exclude='/mnt/*' \
    --exclude='/media/*' \
    --exclude='/lost+found' \
    / "$MNT/"

mkdir -p "$MNT"/{dev,proc,sys,tmp,run,mnt,media}
chmod 1777 "$MNT/tmp"

echo "[6/6] Updating UUIDs in /etc/fstab, /boot/armbianEnv.txt, and /boot/extlinux/extlinux.conf..."
OLD_ROOT_UUID="$(blkid -s UUID -o value "$ROOT_SRC")"
OLD_BOOT_UUID=""
if [ -n "$BOOT_SRC" ]; then
    OLD_BOOT_UUID="$(blkid -s UUID -o value "$BOOT_SRC")"
fi

for cfg in "$MNT/etc/fstab" "$MNT/boot/armbianEnv.txt" "$MNT/boot/extlinux/extlinux.conf"; do
    [ -f "$cfg" ] || continue
    if [ -n "$OLD_ROOT_UUID" ]; then
        sed -i "s/$OLD_ROOT_UUID/$NEW_ROOT_UUID/g" "$cfg"
    fi
    if [ -n "$OLD_BOOT_UUID" ]; then
        sed -i "s/$OLD_BOOT_UUID/$NEW_BOOT_UUID/g" "$cfg"
    fi
done

sync
cleanup
trap - EXIT

echo
echo "Done! Power off, remove the MicroSD card, and power on to boot from internal eMMC."
