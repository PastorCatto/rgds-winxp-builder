#!/bin/sh
# Turns both screens off when the RG DS has not been touched for a while: the
# XP Wayland session has no screen saver or power scheme of its own. The
# seconds are in ~/.config/rgds-screen-timeout (default 300, 0 never).
#   rgds-screen-timeout.sh          wait for idleness (from the session start)
#   rgds-screen-timeout.sh off|on   what swayidle runs
set -u
waiting="${XDG_RUNTIME_DIR:-/tmp}/rgds-screen-off.pid"

# Whether this session is on the screens. While the logon screen covers it,
# power commands leave the screens half switched.
shown() {
    [ "$(loginctl show-session "${XDG_SESSION_ID:-}" -p Active --value 2>/dev/null)" != no ]
}

idle_seconds() {
    seconds=300
    if [ -r "$HOME/.config/rgds-screen-timeout" ]; then
        seconds=$(tr -dc '0-9' < "$HOME/.config/rgds-screen-timeout")
    fi
    echo "${seconds:-300}"
}

sound_playing() {
    grep -qs RUNNING /proc/asound/card*/pcm*p/sub*/status
}

# A game on the controller: its presses do not count as activity here. Every
# emulator run holds a lock, named for the process that took it.
game_running() {
    for lock in /run/rgds-gamepad-locks/*.lock; do
        pid=${lock##*/}
        [ -e "$lock" ] && [ -d "/proc/${pid%.lock}" ] && return 0
    done
    return 1
}

case "${1:-}" in
off)
    # Not while something plays (a video, a game), nor while hidden: looked at
    # again later. swayidle asks only once, and touches on the logon screen do
    # not reach it, so after that screen the whole time is waited again.
    (
        hidden=
        while :; do
            if ! shown; then
                hidden=yes; sleep 10
            elif sound_playing || game_running; then
                sleep 30
            elif [ -n "$hidden" ]; then
                hidden=; sleep "$(idle_seconds)"
            else
                break
            fi
        done
        exec wlopm --off '*'
    ) >/dev/null 2>&1 &
    echo $! > "$waiting"
    ;;
on)
    [ -f "$waiting" ] && kill "$(cat "$waiting")" 2>/dev/null
    rm -f "$waiting"
    wlopm --on '*' >/dev/null 2>&1
    ;;
*)
    command -v swayidle >/dev/null && command -v wlopm >/dev/null || exit 0
    seconds=$(idle_seconds)
    [ "$seconds" -gt 0 ] || exit 0
    exec swayidle -w timeout "$seconds" "$0 off" resume "$0 on" after-resume "$0 on"
    ;;
esac
