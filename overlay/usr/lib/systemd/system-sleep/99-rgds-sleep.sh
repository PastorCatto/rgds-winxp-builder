#!/usr/bin/env bash
# Anbernic RG DS suspend/resume hardware hook:
#   - pre:  cleanly turn off PWM indicator LEDs before deep S3 sleep
#   - post: restore RK817 speaker routing, LED daemon, and X11 dual-touch mapping
case "$1" in
    pre)
        systemctl stop rgds-leds.service 2>/dev/null || true
        for led in /sys/class/leds/green:power /sys/class/leds/red:status /sys/class/leds/amber:charging; do
            echo none > "$led/trigger" 2>/dev/null || true
            echo 0 > "$led/brightness" 2>/dev/null || true
        done
        ;;
    post)
        systemctl restart rgds-audio-init.service 2>/dev/null || true
        systemctl start rgds-leds.service 2>/dev/null || true
        (
            sleep 1.5
            XAUTH="$(ls /var/run/lightdm/root/:0 /home/*/.Xauthority 2>/dev/null | head -n1)"
            DISPLAY=:0 XAUTHORITY="$XAUTH" /usr/local/bin/rgds-map-touch.sh 2>/dev/null || true
        ) &
        ;;
esac
exit 0
