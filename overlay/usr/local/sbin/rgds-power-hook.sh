#!/bin/bash
# Put the RK817 battery shim (/usr/local/src/librgds-power.c) in front of Wine:
#   rgds-power-hook.sh WRAPPER...      the Box64 "wine" wrappers to change
# Without it Wine shows the RG DS's battery as full and always on mains.
set -euo pipefail
LIB=/usr/local/lib/librgds-power.so
line='case "${LD_PRELOAD:-}" in *librgds-power.so*) ;; *) [ ! -f '$LIB' ] || export LD_PRELOAD="'$LIB'${LD_PRELOAD:+:$LD_PRELOAD}" ;; esac'
for wrapper in "$@"; do
    grep -q 'librgds-power' "$wrapper" && continue
    sed -i "1a $line" "$wrapper"
done
