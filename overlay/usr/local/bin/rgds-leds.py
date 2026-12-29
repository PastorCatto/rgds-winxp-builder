#!/usr/bin/env python3
"""
Anbernic RG DS Physical Indicator LED Daemon (Battery % + DS-Style Wi-Fi LED).

Verified physical light-pipe diode wiring on Anbernic RG DS (RK3568):
  - TOP light pipe (bi-color Green + Red PWM):
      * green:power (0..255 PWM) + red:status (0..255 PWM)
      * Drives Battery % multi-color gradient:
          >= 60% : Green
          35-59% : Smooth Green -> Yellow blend
          15-34% : Smooth Yellow -> Orange blend
          8-14%  : Solid Red
          < 8%   : Blinking Red (critical)
          Charging: Gentle breathing pulse of the current battery % color
  - BOTTOM light pipe (single-color Amber PWM):
      * amber:charging (0..255 PWM) — Nintendo DS-style Wi-Fi indicator:
          Wi-Fi connected & idle : Solid steady Amber (170)
          Wi-Fi TX/RX activity   : Crisp rapid DS-style flicker (255 <-> 18)
          Wi-Fi disconnected/off : OFF (0)
"""
import subprocess
import time

LED_TOP_GREEN = "/sys/class/leds/green:power"
LED_TOP_RED = "/sys/class/leds/red:status"
LED_BOT_AMBER = "/sys/class/leds/amber:charging"

BAT_CAP = "/sys/class/power_supply/rk817-battery/capacity"
CHG_ONLINE = "/sys/class/power_supply/rk817-charger/online"
WLAN_OPER = "/sys/class/net/wlan0/operstate"
WLAN_CARRIER = "/sys/class/net/wlan0/carrier"
WLAN_FLAGS = "/sys/class/net/wlan0/flags"
WLAN_RX = "/sys/class/net/wlan0/statistics/rx_packets"
WLAN_TX = "/sys/class/net/wlan0/statistics/tx_packets"


def read_str(path, default=""):
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except OSError:
        return default


def read_int(path, default=0):
    s = read_str(path, "")
    try:
        return int(s)
    except ValueError:
        return default


def write_str(path, val):
    try:
        with open(path, "w") as f:
            f.write(f"{val}\n")
    except OSError:
        pass


def set_brightness(led_dir, val):
    write_str(f"{led_dir}/brightness", max(0, min(255, int(val))))


def set_trigger(led_dir, trig):
    write_str(f"{led_dir}/trigger", trig)


def wifi_connected():
    """Returns True only when Wi-Fi radio is enabled and wlan0 has an active link."""
    try:
        out = subprocess.check_output(
            ["nmcli", "radio", "wifi"], stderr=subprocess.DEVNULL, text=True, timeout=2
        ).strip().lower()
        if out == "disabled":
            return False
    except Exception:
        pass

    flags = read_str(WLAN_FLAGS, "")
    if not flags:
        return False
    try:
        if (int(flags, 16) & 0x1) == 0:  # IFF_UP not set
            return False
    except ValueError:
        return False

    return read_str(WLAN_OPER, "down").lower() == "up" and read_str(WLAN_CARRIER, "0") == "1"


def main():
    # Take direct PWM ownership of all 3 diodes
    for led in (LED_TOP_GREEN, LED_TOP_RED, LED_BOT_AMBER):
        set_trigger(led, "none")

    tick = 0
    last_bat_check = 0.0
    last_wifi_check = 0.0
    cap = 100
    charging = False
    wifi_up = False
    prev_pkts = read_int(WLAN_RX) + read_int(WLAN_TX)
    last_active_t = 0.0
    flicker_on = False

    while True:
        now = time.monotonic()

        # Refresh battery + Wi-Fi link status every 1.5s
        if now - last_bat_check >= 1.5:
            cap = read_int(BAT_CAP, 100)
            charging = read_str(CHG_ONLINE, "0") == "1"
            last_bat_check = now

        if now - last_wifi_check >= 1.5:
            wifi_up = wifi_connected()
            last_wifi_check = now

        # --- TOP LED (bi-color Green + Red): Battery % multi-color gradient ---
        if charging:
            phase = (tick // 3) % 12
            pulse = 0.50 + 0.50 * (phase / 5.0 if phase < 6 else (11 - phase) / 5.0)
        else:
            pulse = 1.0

        if cap >= 60:
            g_val, r_val = int(220 * pulse), 0
        elif cap >= 35:
            # Smooth Green -> Yellow (59% -> 35%)
            t = (60 - cap) / 25.0
            g_val = int(220 * pulse)
            r_val = int((60 + 160 * t) * pulse)
        elif cap >= 15:
            # Smooth Yellow -> Orange (34% -> 15%)
            t = (35 - cap) / 20.0
            g_val = int((180 - 145 * t) * pulse)
            r_val = int(245 * pulse)
        elif cap >= 8:
            g_val, r_val = 0, int(255 * pulse)
        else:
            # Critical < 8%: rapid blinking Red
            g_val, r_val = 0, (255 if ((tick // 3) % 2 == 0) else 0)

        set_brightness(LED_TOP_GREEN, g_val)
        set_brightness(LED_TOP_RED, r_val)

        # --- BOTTOM LED (Amber): Nintendo DS Wi-Fi LED (steady idle, flicker on traffic, OFF disconnected) ---
        if not wifi_up:
            set_brightness(LED_BOT_AMBER, 0)
            flicker_on = False
        else:
            cur_pkts = read_int(WLAN_RX) + read_int(WLAN_TX)
            if cur_pkts != prev_pkts:
                prev_pkts = cur_pkts
                last_active_t = now
            if now - last_active_t < 0.25:
                flicker_on = not flicker_on
                set_brightness(LED_BOT_AMBER, 255 if flicker_on else 18)
            else:
                set_brightness(LED_BOT_AMBER, 170)

        tick += 1
        time.sleep(0.12)


if __name__ == "__main__":
    main()
