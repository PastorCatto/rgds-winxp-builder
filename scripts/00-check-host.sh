#!/usr/bin/env bash
# Check host machine prerequisites for modding Armbian ARM64 images on Debian x86_64
set -euo pipefail

export PATH="$PATH:/usr/sbin:/sbin"

REQUIRED_CMDS=(
    losetup
    parted
    sfdisk
    xz
    zstd
    rsync
    git
    qemu-aarch64-static
    dtc
    debootstrap
)

OPTIONAL_CMDS=(
    rkdeveloptool
    upgrade_tool
)

MISSING=()
echo "=== Checking required host tools ==="
for cmd in "${REQUIRED_CMDS[@]}"; do
    if command -v "$cmd" >/dev/null 2>&1; then
        printf "  [OK]      %s (%s)\n" "$cmd" "$(command -v "$cmd")"
    else
        printf "  [MISSING] %s\n" "$cmd"
        MISSING+=("$cmd")
    fi
done

echo
echo "=== Checking optional Rockchip USB flash tools ==="
for cmd in "${OPTIONAL_CMDS[@]}"; do
    if command -v "$cmd" >/dev/null 2>&1; then
        printf "  [OK]      %s (%s)\n" "$cmd" "$(command -v "$cmd")"
    else
        printf "  [absent]  %s\n" "$cmd"
    fi
done

echo
echo "=== Checking binfmt_misc for qemu-aarch64 ==="
if [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
    echo "  [OK]      qemu-aarch64 binfmt registered"
else
    echo "  [MISSING] qemu-aarch64 binfmt not active (install qemu-user-static / binfmt-support)"
fi

if [ "${#MISSING[@]}" -gt 0 ]; then
    echo
    echo "Install missing Debian packages with:"
    echo "  sudo apt update && sudo apt install -y qemu-user-static binfmt-support device-tree-compiler debootstrap rsync dosfstools e2fsprogs"
    exit 1
fi

echo
echo "All required host tools are ready!"
