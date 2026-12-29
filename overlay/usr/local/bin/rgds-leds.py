#!/usr/bin/env python3
"""
Anbernic RG DS Physical Indicator LED Daemon (Battery % + Wi-Fi Activity).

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
      * amber:charging (0..255 PWM, kernel mac80211 `phy0tpt` trigger)
      * Wi-Fi connected    : kernel `phy0tpt` (steady Amber, blinks with real TX/RX activity!)
      * Wi-Fi disconnected : OFF (trigger=none, brightness=0)
      * Wi-Fi disabled     : OFF (trigger=none, brightness=0)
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


def read_str(path, default=""):
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except OSError:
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
    # Take manual PWM ownership of top bi-color (green + red) LED
    set_trigger(LED_TOP_GREEN, "none")
    set_trigger(LED_TOP_RED, "none")

    tick = 0
    last_wifi_check = 0.0
    wifi_up = None

    while True:
        now = time.monotonic()
        cap_s = read_str(BAT_CAP, "100")
        cap = int(cap_s) if cap_s.isdigit() else 100
        charging = read_str(CHG_ONLINE, "0") == "1"

        # --- TOP LED (bi-color Green + Red): Battery % color gradient ---
        if charging:
            phase = tick % 12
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
            # Low battery: solid Red
            g_val, r_val = 0, int(255 * pulse)
        else:
            # Critical < 8%: rapid blinking Red
            g_val, r_val = 0, (255 if (tick % 2 == 0) else 0)

        set_brightness(LED_TOP_GREEN, g_val)
        set_brightness(LED_TOP_RED, r_val)

        # --- BOTTOM LED (Amber): Wi-Fi activity blink when connected, OFF when disconnected ---
        if now - last_wifi_check >= 1.5:
            cur_up = wifi_connected()
            if cur_up != wifi_up:
                wifi_up = cur_up
                if wifi_up:
                    # Kernel mac80211 throughput trigger: blinks live with real TX/RX packets!
                    set_trigger(LED_BOT_AMBER, "phy0tpt")
                else:
                    set_trigger(LED_BOT_AMBER, "none")
                    set_brightness(LED_BOT_AMBER, 0)
            last_wifi_check = now

        tick += 1
        time.sleep(0.5)


if __name__ == "__main__":
    main()
