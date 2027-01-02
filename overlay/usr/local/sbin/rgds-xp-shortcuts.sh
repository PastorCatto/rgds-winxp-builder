#!/usr/bin/env bash
# The RG DS's own programs in XP: Windows Update, Crate, the Handheld Console and
# the Performance Tuner at the top of All Programs (where XP has Windows Update),
# the last three also on the desktop, and the Console and Tuner on the desktop's
# right-click menu. Run as the desktop user once the XP prefix is set up.
set -u
W=$HOME/win4wine/.local
# The session's prefix is the one all shells share; shells/xp is its template.
export WINEPREFIX=$W/shared WINEDEBUG=-all WINEDLLOVERRIDES=winemenubuilder.exe=d
[ -d "$WINEPREFIX/drive_c" ] || WINEPREFIX=$W/shells/xp
[ -f "$WINEPREFIX/drive_c/xp/bin/linux-launch.exe" ] || { echo "no XP prefix in $WINEPREFIX" >&2; exit 1; }
wine=$W/wine-box64/bin/wine

LAUNCH='C:\xp\bin\linux-launch.exe'
MENU='C:\ProgramData\Microsoft\Windows\Start Menu'
DESKTOP='C:\users\Public\Desktop'
# XP's own icons, from the user's XP: Solitaire, Task Manager and Power Options
GAMES_ICON='C:\windows\system32\sol.exe|0'
CONSOLE_ICON='C:\windows\system32\taskmgr.exe|0'
TUNER_ICON='C:\windows\system32\powercfg.cpl|0'

# linux-links.exe reads: link, target, arguments, directory, icon|index, description.
link() {    # FOLDER NAME PROGRAM ICON DESCRIPTION
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$1\\$2.lnk" "$LAUNCH" "$3" 'C:\' "$4" "$5"
}
links() {
    link "$MENU" 'Windows Update' /usr/local/bin/rgds-windows-update.py \
        'C:\windows\system32\shell32.dll|13' 'Keep your computer up to date with the latest updates.'
    for folder in "$MENU" "$DESKTOP"; do
        link "$folder" 'Crate' /usr/local/bin/rgds-crate.py \
            "$GAMES_ICON" 'Play your games.'
        link "$folder" 'Handheld Console' /usr/local/bin/rgds-console.py \
            "$CONSOLE_ICON" 'Screens, speed, temperatures and memory.'
        link "$folder" 'Performance Tuner' /usr/local/bin/rgds-tuner.py \
            "$TUNER_ICON" 'Processor and graphics clocks.'
    done
}

# Wine may kill a tool as it exits (Box64), so what it did counts, not its status.
added=
for attempt in 1 2 3; do
    out=$(links | "$wine" "$WINEPREFIX/drive_c/xp/bin/linux-links.exe" 2>/dev/null)
    case $out in "ok "*) added=yes; break ;; esac
done
[ -n "$added" ] || { echo "could not add the shortcuts: $out" >&2; exit 1; }

# XP's desktop shows no plain registry verbs: a small shell extension of ours
# (src/rgds-menu in the builder) adds the two entries to its right-click menu.
CLSID='{8E0B5A52-3C1D-4B9E-9A4F-524744530001}'
DLL=/usr/local/share/rgds/rgds-menu.dll
[ -f "$DLL" ] || { echo "no $DLL" >&2; exit 1; }
# A running shell has the old copy mapped: put a new file there, never rewrite it.
if ! cmp -s "$DLL" "$WINEPREFIX/drive_c/xp/bin/rgds-menu.dll"; then
    install -m 644 "$DLL" "$WINEPREFIX/drive_c/xp/bin/rgds-menu.dll.new" &&
        mv "$WINEPREFIX/drive_c/xp/bin/rgds-menu.dll.new" "$WINEPREFIX/drive_c/xp/bin/rgds-menu.dll" || exit 1
fi

# XP's shell is 32-bit, in a prefix that may be 64-bit: /reg:32 puts the class
# where the shell looks for it.
reg_set() {     # KEY [VALUE-NAME] DATA
    local key=$1 name=(/ve)
    [ $# -eq 3 ] && name=(/v "$2")
    for attempt in 1 2 3; do
        "$wine" reg add "$key" "${name[@]}" /d "${!#}" /f /reg:32 >/dev/null 2>&1
        "$wine" reg query "$key" "${name[@]}" /reg:32 2>/dev/null | grep -q REG_SZ && return 0
    done
    echo "could not write $key" >&2
    return 1
}
reg_set "HKCR\\CLSID\\$CLSID\\InprocServer32" 'C:\xp\bin\rgds-menu.dll' &&
    reg_set "HKCR\\CLSID\\$CLSID\\InprocServer32" ThreadingModel Apartment &&
    reg_set "HKCR\\Directory\\Background\\shellex\\ContextMenuHandlers\\RgdsMenu" "$CLSID" &&
    echo "Added Windows Update, Crate, the Handheld Console and the Performance Tuner to XP"
