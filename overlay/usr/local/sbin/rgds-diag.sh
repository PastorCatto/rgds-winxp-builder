#!/usr/bin/env bash
# On-device hardware diagnostic for Anbernic RG DS (run over SSH or console)
set -euo pipefail

echo "=== RG DS Hardware & Armbian Diagnostics ==="
echo "Date: $(date -Iseconds)"
echo "Kernel: $(uname -a)"
echo "Page size: $(getconf PAGESIZE) bytes"
echo "Memory:"
free -h
echo

echo "=== Block Devices (SD vs eMMC) ==="
lsblk -o NAME,SIZE,TYPE,MOUNTPOINT,MODEL,TRAN,FSTYPE,UUID
echo
echo "Root source: $(findmnt -no SOURCE / || true)"
for mmc in /sys/block/mmcblk*; do
    [ -d "$mmc" ] || continue
    dev=$(basename "$mmc")
    type_file="$mmc/device/type"
    name_file="$mmc/device/name"
    echo "  /dev/$dev -> type=$(cat "$type_file" 2>/dev/null || echo '?') name=$(cat "$name_file" 2>/dev/null || echo '?')"
done
echo

echo "=== DRM Displays & Connectors ==="
for conn in /sys/class/drm/card*-*; do
    [ -d "$conn" ] || continue
    name=$(basename "$conn")
    status=$(cat "$conn/status" 2>/dev/null || echo "unknown")
    modes=$(tr '\n' ' ' < "$conn/modes" 2>/dev/null || true)
    echo "  $name: status=$status modes=[$modes]"
done
echo

echo "=== Input Devices (Touchscreens & Gamepad) ==="
for ev in /dev/input/event*; do
    [ -e "$ev" ] || continue
    props=$(udevadm info --query=property --name="$ev" 2>/dev/null || true)
    if echo "$props" | grep -qE 'ID_INPUT_TOUCHSCREEN=1|ID_INPUT_JOYSTICK=1|ID_INPUT_KEY=1'; then
        name=$(cat "/sys/class/input/$(basename "$ev")/device/name" 2>/dev/null || echo "unknown")
        id_path=$(echo "$props" | grep '^ID_PATH=' | head -n1 || true)
        flags=$(echo "$props" | grep -E '^ID_INPUT_(TOUCHSCREEN|JOYSTICK|KEY)=1' | tr '\n' ' ')
        echo "  $ev | name='$name' | $id_path | $flags"
    fi
done
echo

echo "=== RG DS Custom Touch Symlinks ==="
ls -la /dev/input/rgds-* 2>/dev/null || echo "  (none yet)"
echo

echo "=== Touch Quick-Test Tip ==="
echo "Run: sudo evtest /dev/input/rgds-touch-bus1   (tap top vs bottom to identify which bus is top!)"
echo "Run: sudo evtest /dev/input/rgds-touch-bus2"
