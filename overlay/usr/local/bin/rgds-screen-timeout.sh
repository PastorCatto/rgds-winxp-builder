#!/bin/sh
# Shows XP's screen saver, and turns both screens off, when the RG DS has not
# been touched for a while: the XP Wayland session does neither itself.  The
# saver and its wait are chosen in Display Properties.  The seconds until the
# screens are off are in ~/.config/rgds-screen-timeout (default 300, 0 never);
# with a saver they count from when it starts.
#   rgds-screen-timeout.sh          wait for idleness (from the session start)
#   rgds-screen-timeout.sh off|on   what swayidle runs
set -u
waiting="${XDG_RUNTIME_DIR:-/tmp}/rgds-screen-off.pid"
saving="${XDG_RUNTIME_DIR:-/tmp}/rgds-screensaver.pid"     # "pid secure"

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

# swayidle's wait: XP's shortest for a screen saver, or less if the screens are
# to go off sooner.  The saver's own wait is read when this one has passed.
first_wait() {
    off=$(idle_seconds)
    if [ "$off" -gt 0 ] && [ "$off" -lt 60 ]; then echo "$off"; else echo 60; fi
}

saver() { /usr/local/bin/rgds-screensaver.py "$@"; }

# Waits while the screens are in use: while something plays (a video, a game),
# or they show the logon screen.  swayidle asks only once, and touches on that
# screen do not reach it, so after it the whole of $1 is waited again.
until_unused() {
    hidden=
    while :; do
        if ! shown; then
            hidden=yes; sleep 10
        elif sound_playing || game_running; then
            sleep 30
        elif [ -n "$hidden" ]; then
            hidden=; sleep "$1"
        else
            return
        fi
    done
}

stop_saver() {
    [ -f "$saving" ] || return 0
    read -r pid _ < "$saving"
    grep -qs rgds-screensaver "/proc/$pid/cmdline" && kill "$pid"
}

# XP's "On resume, password protect": lock as Win+L does.
lock_if_secure() {
    [ -f "$saving" ] || return 0
    read -r _ secure < "$saving"
    [ "$secure" = 1 ] && [ -n "${WIN4WINE_IPC:-}" ] || return 0
    printf 'lock\n' > "$WIN4WINE_IPC/lock-request.tmp" &&
        mv -f "$WIN4WINE_IPC/lock-request.tmp" "$WIN4WINE_IPC/lock-request"
}

case "${1:-}" in
off)
    (
        first=$(first_wait)
        off=$(idle_seconds)
        if chosen=$(saver settings); then
            wait=${chosen% *}
            [ "$wait" -gt "$first" ] && sleep $((wait - first))
            until_unused "$wait"
            # not through saver(): $! has to be the program, for stop_saver
            /usr/local/bin/rgds-screensaver.py run &
            echo "$! ${chosen#* }" > "$saving"
            [ "$off" -gt 0 ] || exit 0
            sleep "$off"; until_unused "$off"
            stop_saver
        else
            [ "$off" -gt 0 ] || exit 0
            sleep $((off - first)); until_unused "$off"
        fi
        exec wlopm --off '*'
    ) >/dev/null 2>&1 &
    echo $! > "$waiting"
    ;;
on)
    [ -f "$waiting" ] && kill "$(cat "$waiting")" 2>/dev/null
    rm -f "$waiting"
    wlopm --on '*' >/dev/null 2>&1
    stop_saver 2>/dev/null
    lock_if_secure
    rm -f "$saving"
    ;;
*)
    command -v swayidle >/dev/null && command -v wlopm >/dev/null || exit 0
    exec swayidle -w timeout "$(first_wait)" "$0 off" resume "$0 on" after-resume "$0 on"
    ;;
esac
