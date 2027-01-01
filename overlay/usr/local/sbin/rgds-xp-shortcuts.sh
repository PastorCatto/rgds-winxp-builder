#!/usr/bin/env bash
# "Windows Update" in XP's Start menu, at the top of All Programs, where XP has
# it. Run as the desktop user once the XP prefix is set up.
set -u
W=$HOME/win4wine/.local
# The session's prefix is the one all shells share; shells/xp is its template.
export WINEPREFIX=$W/shared WINEDEBUG=-all WINEDLLOVERRIDES=winemenubuilder.exe=d
[ -d "$WINEPREFIX/drive_c" ] || WINEPREFIX=$W/shells/xp
[ -f "$WINEPREFIX/drive_c/xp/bin/linux-launch.exe" ] || { echo "no XP prefix in $WINEPREFIX" >&2; exit 1; }

# linux-links.exe reads: link, target, arguments, directory, icon|index, description.
line=$(printf '%s\t%s\t%s\t%s\t%s\t%s' \
    'C:\ProgramData\Microsoft\Windows\Start Menu\Windows Update.lnk' \
    'C:\xp\bin\linux-launch.exe' \
    '/usr/local/bin/rgds-windows-update.py' \
    'C:\' \
    'C:\windows\system32\shell32.dll|13' \
    'Keep your computer up to date with the latest updates.')
# Wine may kill the tool as it exits (Box64), so its "ok" counts, not its status.
for attempt in 1 2 3; do
    out=$(printf '%s\n' "$line" | "$W/wine-box64/bin/wine" "$WINEPREFIX/drive_c/xp/bin/linux-links.exe" 2>/dev/null)
    case $out in "ok "*) echo "Added Windows Update to the Start menu"; exit 0 ;; esac
done
echo "could not add the Windows Update shortcut: $out" >&2
exit 1
