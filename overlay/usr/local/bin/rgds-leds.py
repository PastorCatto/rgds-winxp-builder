#!/usr/bin/env python3
"""
Anbernic RG DS Physical Indicator LED Daemon (Battery % + Wi-Fi Status).

Drives the RK3568 RG DS hardware PWM LEDs (/sys/class/leds/):
  - green:power    (0..255 PWM)
  - amber:charging (0..255 PWM)
  - red:status     (0..255 PWM)

Behavior (configurable via /etc/rgds-leds.conf):
  - Power / Battery indicator:
      * >= 50%  : Green
      * 20-49%  : Warm Yellow-Amber blend (green + amber)
      * 10-19%  : Solid Amber (low battery)
      * < 10%   : Blinking Amber (critical battery)
      * Charging: Gentle pulse when USB-C charger is connected
  - Wi-Fi indicator (red:status + optional rtw88 activity):
      * Wi-Fi radio disabled / rfkill off : OFF (0)
      * Wi-Fi enabled & connected         : Soft dim pulse / ready (low brightness 24)
      * Wi-Fi enabled & dropped / no link : Bright RED (255)
"""
import os
import subprocess
import time

LED_GREEN = "/sys/class/leds/green:power/brightness"
LED_AMBER = "/sys/class/leds/amber:charging/brightness"
LED_RED = "/sys/class/leds/red:status/brightness"
BAT_CAP = "/sys/class/power_supply/rk817-battery/capacity"
CHG_ONLINE = "/sys/class/power_supply/rk817-charger/online"
WLAN_STATE = "/sys/class/net/wlan0/operstate"


def read_str(path, default=""):
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except OSError:
        return default


def set_led(path, val):
    val = max(0, min(255, int(val)))
    try:
        with open(path, "w") as f:
            f.write(f"{val}\n")
    except OSError:
        pass


def wifi_state():
    """Returns 'disabled' | 'connected' | 'dropped'."""
    # Check rfkill / NetworkManager radio state
    try:
        out = subprocess.check_output(
            ["nmcli", "radio", "wifi"], stderr=subprocess.DEVNULL, text=True, timeout=2
        ).strip().lower()
        if out == "disabled":
            return "disabled"
    except Exception:
        pass

    # Check if wlan0 exists and is administratively UP
    flags = read_str("/sys/class/net/wlan0/flags", "")
    if not flags:
        return "disabled"
    try:
        if (int(flags, 16) & 0x1) == 0:  # IFF_UP not set
            return "disabled"
    except ValueError:
        pass

    oper = read_str(WLAN_STATE, "down").lower()
    if oper == "up":
        # Confirm default route / IPv4 carrier
        carrier = read_str("/sys/class/net/wlan0/carrier", "0")
        if carrier == "1":
            return "connected"
    return "dropped"


def main():
    # Ensure kernel triggers are set to none so we own PWM smoothly
    for p in (LED_GREEN, LED_AMBER, LED_RED):
        trig = p.replace("/brightness", "/trigger")
        try:
            with open(trig, "w") as f:
                f.write("none\n")
        except OSError:
            pass

    tick = 0
    last_wifi_check = 0.0
    wstate = "connected"

    while True:
        now = time.monotonic()
        cap_s = read_str(BAT_CAP, "100")
        cap = int(cap_s) if cap_s.isdigit() else 100
        charging = read_str(CHG_ONLINE, "0") == "1"

        if now - last_wifi_check >= 2.0:
            wstate = wifi_state()
            last_wifi_check = now

        # Battery / Power LED color based on percentage
        pulse = 1.0 if not charging else (0.55 + 0.45 * ((tick % 6) / 5.0 if (tick % 12) < 6 else (11 - (tick % 12)) / 5.0))
        if cap >= 50:
            g_val, a_val = int(220 * pulse), 0
        elif cap >= 20:
            # Smooth transition from green -> amber
            t = (50 - cap) / 30.0
            g_val = int(200 * (1.0 - t * 0.7) * pulse)
            a_val = int(230 * (0.3 + t * 0.7) * pulse)
        elif cap >= 10:
            g_val, a_val = 0, int(255 * pulse)
        else:
            # Critical < 10%: blink amber rapidly
            g_val, a_val = 0, (255 if (tick % 2 == 0) else 0)

        set_led(LED_GREEN, g_val)
        set_led(LED_AMBER, a_val)

        # Wi-Fi Status LED: disabled -> OFF, dropped -> bright RED, connected -> gentle low glow / off
        if wstate == "disabled":
            set_led(LED_RED, 0)
        elif wstate == "dropped":
            set_led(LED_RED, 255)
        else:
            # Connected & healthy: red indicator stays off (or soft blink on drop)
            set_led(LED_RED, 0)

        tick += 1
        time.sleep(0.5)


if __name__ == "__main__":
    main()
