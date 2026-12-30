#!/usr/bin/env python3
"""
Anbernic RG DS Unified Gamepad Daemon
  (Desktop Keyboard <-> Joystick Mouse <-> Xbox One Controller + Dual Brightness).

Merges the RG DS's four hardware input devices:
  - gpio-keys-control (D-Pad, A/B/X/Y, L1/R1/L2/R2, Select/Start, L3/R3, Anbernic/Menu=KEY_HOME)
  - adc-joystick      (Left & Right analog sticks, 15..1023)
  - adc-keys-home     (Home/Back hybrid button = BTN_MODE)
  - adc-keys-play     (Back/Play button = KEY_PLAYPAUSE)

Desktop & Mouse Controls:
  - Anbernic button (KEY_HOME):
      * Short tap               -> Windows Start Menu (KEY_LEFTMETA)
      * Hold + D-Pad Up / Down  -> Adjust brightness on BOTH screens (works in ALL modes!)
  - Home/Back hybrid button (BTN_MODE / KEY_PLAYPAUSE):
      * Short tap (< 0.65s)     -> Alt+Tab
      * Hold (>= 0.65s)         -> Ctrl+Alt+Delete (Windows XP Task Manager / Security)
  - SELECT button:
      * Short tap               -> Toggle Joystick Mouse Mode <-> Touchscreen/Keyboard Mode
      * SELECT + Anbernic/Home  -> Toggle Xbox One Controller Mode <-> Desktop Mode
  - Shoulder hotkeys (handled globally by rgds-tray.py):
      * L1 (F13) -> Snap active window to Top Screen (640x480)
      * R1 (F14) -> Snap active window to Bottom Screen (640x480)
      * L2 (F15) -> Toggle Touch Keyboard ON/OFF
      * R2 (F16) -> Stretch active window across Both Screens (640x960)
  - Joystick Mouse Mode (when toggled ON via SELECT):
      * Left Stick  -> Smooth mouse cursor (60 Hz)
      * Right Stick -> Vertical scroll wheel
      * A (Right)   -> Left Click (supports drag)
      * B (Bottom)  -> Right Click
      * L3 / R3     -> Middle Click
"""
import glob
import os
import select
import time
import evdev
from evdev import ecodes as e, UInput, AbsInfo

LOCK_DIR = "/run/rgds-gamepad-locks"
MODE_FILE = "/run/rgds-gamepad-mode"
MOUSE_FILE = "/run/rgds-mouse-mode"

# Hardware sources we exclusively grab so split js0/js1 never cause double inputs
SRC_NAMES = {"gpio-keys-control", "adc-joystick", "adc-keys-home", "adc-keys-play"}

# Special hardware buttons
ANBERNIC_BTN = e.KEY_HOME
HOME_BACK_BTNS = {e.BTN_MODE, e.KEY_PLAYPAUSE}
HOME_HOLD_SEC = 0.65

# Desktop keyboard mappings (Nintendo DS printed labels: A/Right=Enter, B/Bottom=Esc)
DESK_MAP = {
    e.BTN_DPAD_UP: e.KEY_UP,
    e.BTN_DPAD_DOWN: e.KEY_DOWN,
    e.BTN_DPAD_LEFT: e.KEY_LEFT,
    e.BTN_DPAD_RIGHT: e.KEY_RIGHT,
    e.BTN_START: e.KEY_SPACE,       # Start -> Space (Play/Pause)
    e.BTN_EAST: e.KEY_ENTER,        # A (Right)  -> Enter / Confirm
    e.BTN_SOUTH: e.KEY_ESC,         # B (Bottom) -> Esc / Cancel
    e.BTN_WEST: e.KEY_HOME,         # Y (Left)   -> Home
    e.BTN_TL: e.KEY_F13,            # L1 -> Send Active Window to Top Screen
    e.BTN_TR: e.KEY_F14,            # R1 -> Send Active Window to Bottom Screen
    e.BTN_TL2: e.KEY_F15,           # L2 -> Toggle Touch Keyboard
    e.BTN_TR2: e.KEY_F16,           # R2 -> Span Active Window Across Both Screens
}
DESK_COMBO = {
    e.BTN_NORTH: (e.KEY_LEFTCTRL, e.KEY_F4),  # X -> Ctrl+F4
}

# Physical RG DS buttons -> standard Linux xpad Xbox One button codes
XBOX_BTN_MAP = {
    e.BTN_SOUTH: e.BTN_SOUTH,    # Bottom -> Xbox A (RetroPad B)
    e.BTN_EAST: e.BTN_EAST,      # Right  -> Xbox B (RetroPad A)
    e.BTN_WEST: e.BTN_NORTH,     # Left   -> Xbox X (RetroPad Y)
    e.BTN_NORTH: e.BTN_WEST,     # Top    -> Xbox Y (RetroPad X)
    e.BTN_TL: e.BTN_TL,          # L1     -> LB
    e.BTN_TR: e.BTN_TR,          # R1     -> RB
    e.BTN_SELECT: e.BTN_SELECT,  # Select -> View
    e.BTN_START: e.BTN_START,    # Start  -> Menu
    e.BTN_MODE: e.BTN_MODE,      # Home   -> Xbox Guide
    e.KEY_HOME: e.BTN_MODE,      # Anbernic -> Xbox Guide
    e.BTN_THUMBL: e.BTN_THUMBL,  # L3     -> LS
    e.BTN_THUMBR: e.BTN_THUMBR,  # R3     -> RS
}

ADC_MIN, ADC_MAX = 15, 1023
ADC_MID = (ADC_MIN + ADC_MAX) // 2
DEADZONE = 42


def norm_axis(val, invert=False):
    delta = val - ADC_MID
    if abs(delta) < DEADZONE:
        return 0
    if delta > 0:
        scaled = int((delta - DEADZONE) * 32767 / max(1, (ADC_MAX - ADC_MID - DEADZONE)))
    else:
        scaled = int((delta + DEADZONE) * 32768 / max(1, (ADC_MID - ADC_MIN - DEADZONE)))
    if invert:
        scaled = -scaled
    return max(-32768, min(32767, scaled))


def adjust_dual_brightness(step_pct):
    """Adjust brightness on BOTH RG DS displays (backlight0 & backlight1) in sync."""
    dirs = sorted(glob.glob("/sys/class/backlight/backlight*"))
    if not dirs:
        return
    # Read reference brightness from first panel so both stay perfectly synced
    try:
        max_b = int(open(os.path.join(dirs[0], "max_brightness")).read().strip())
        cur_b = int(open(os.path.join(dirs[0], "brightness")).read().strip())
    except Exception:
        return
    mag = max(1, int(round(max_b * (abs(step_pct) / 100.0))))
    step = mag if step_pct >= 0 else -mag
    min_b = max(1, int(round(max_b * 0.05)))  # Never go pitch black (avoid soft-lock!)
    new_b = max(min_b, min(max_b, cur_b + step))
    for d in dirs:
        try:
            d_max = int(open(os.path.join(d, "max_brightness")).read().strip())
            val = max(1, min(d_max, int(round(new_b * (d_max / max_b)))))
            with open(os.path.join(d, "brightness"), "w") as f:
                f.write(f"{val}\n")
        except Exception:
            pass


def ensure_state_files():
    os.makedirs(LOCK_DIR, exist_ok=True)
    os.chmod(LOCK_DIR, 0o1777)
    for path, default in ((MODE_FILE, "desktop"), (MOUSE_FILE, "off")):
        if not os.path.exists(path):
            with open(path, "w") as f:
                f.write(default + "\n")
            os.chmod(path, 0o666)


def has_live_locks():
    try:
        entries = os.listdir(LOCK_DIR)
    except OSError:
        return False
    alive = False
    for name in entries:
        p = os.path.join(LOCK_DIR, name)
        try:
            pid = int(name.split(".")[0])
            os.kill(pid, 0)
            alive = True
        except (ValueError, ProcessLookupError):
            try:
                os.unlink(p)
            except OSError:
                pass
        except PermissionError:
            alive = True
    return alive


def read_text(path, default):
    try:
        with open(path, "r") as f:
            return f.read().strip().lower()
    except OSError:
        return default


def write_text(path, val):
    try:
        with open(path, "w") as f:
            f.write(val + "\n")
        os.chmod(path, 0o666)
    except OSError:
        pass


def is_xbox_mode():
    return has_live_locks() or read_text(MODE_FILE, "desktop") == "xbox"


def is_mouse_mode():
    return read_text(MOUSE_FILE, "off") == "on"


def open_sources():
    devs = {}
    for path in sorted(evdev.list_devices()):
        try:
            d = evdev.InputDevice(path)
        except Exception:
            continue
        if d.name in SRC_NAMES:
            try:
                d.grab()
            except Exception:
                pass
            devs[d.fd] = d
    return devs


def main():
    ensure_state_files()

    # 1. Virtual keyboard for Desktop / Mouse modes
    desk_keys = set(DESK_MAP.values())
    for seq in DESK_COMBO.values():
        desk_keys.update(seq)
    desk_keys.update({
        e.KEY_LEFTMETA,
        e.KEY_LEFTALT, e.KEY_TAB,
        e.KEY_LEFTCTRL, e.KEY_DELETE,
    })
    ui_kbd = UInput(
        {e.EV_KEY: sorted(desk_keys)},
        name="rgds-pad2key",
        vendor=0x0001,
        product=0x0001,
        version=0x0003,
    )

    # 2. Virtual relative mouse for Joystick Mouse Mode (toggled via SELECT)
    ui_mouse = UInput(
        {
            e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE],
            e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL],
        },
        name="rgds-joymouse",
        vendor=0x0001,
        product=0x0002,
        version=0x0001,
    )

    # 3. Unified Microsoft Xbox One controller (045e:02ea) for Game/Emulator Mode
    xbox_caps = {
        e.EV_KEY: sorted(set(XBOX_BTN_MAP.values())),
        e.EV_ABS: [
            (e.ABS_X, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_Y, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_RX, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_RY, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_Z, AbsInfo(0, 0, 1023, 0, 0, 0)),
            (e.ABS_RZ, AbsInfo(0, 0, 1023, 0, 0, 0)),
            (e.ABS_HAT0X, AbsInfo(0, -1, 1, 0, 0, 0)),
            (e.ABS_HAT0Y, AbsInfo(0, -1, 1, 0, 0, 0)),
        ],
    }
    ui_xbox = UInput(
        xbox_caps,
        name="Microsoft X-Box One pad",
        bustype=e.BUS_USB,
        vendor=0x045E,
        product=0x02EA,
        version=0x0301,
    )

    devs = {}
    while not devs:
        devs = open_sources()
        if not devs:
            time.sleep(1)

    dpad = {e.BTN_DPAD_UP: 0, e.BTN_DPAD_DOWN: 0, e.BTN_DPAD_LEFT: 0, e.BTN_DPAD_RIGHT: 0}
    stick_lx, stick_ly, stick_ry = 0, 0, 0
    rem_x, rem_y, rem_scroll = 0.0, 0.0, 0.0

    # Special button states
    held_select = False
    select_used_chord = False
    held_anbernic = False
    anbernic_used_combo = False
    home_down_at = None
    home_hold_fired = False
    bright_dir = 0           # +1 up, -1 down while Anbernic + D-pad held
    next_bright_repeat = 0.0

    xbox_active = is_xbox_mode()
    mouse_active = is_mouse_mode()
    last_mode_check = time.monotonic()
    last_mouse_tick = time.monotonic()

    def tap_combo(seq):
        for k in seq:
            ui_kbd.write(e.EV_KEY, k, 1)
        ui_kbd.syn()
        time.sleep(0.02)
        for k in reversed(seq):
            ui_kbd.write(e.EV_KEY, k, 0)
        ui_kbd.syn()

    def release_all_desktop():
        for k in desk_keys:
            ui_kbd.write(e.EV_KEY, k, 0)
        ui_kbd.syn()

    def release_all_mouse():
        for b in (e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE):
            ui_mouse.write(e.EV_KEY, b, 0)
        ui_mouse.syn()

    def release_all_xbox():
        for b in set(XBOX_BTN_MAP.values()):
            ui_xbox.write(e.EV_KEY, b, 0)
        for ax in (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY, e.ABS_Z, e.ABS_RZ, e.ABS_HAT0X, e.ABS_HAT0Y):
            ui_xbox.write(e.EV_ABS, ax, 0)
        ui_xbox.syn()

    while True:
        now = time.monotonic()

        # Poll mode files every 0.35s
        if now - last_mode_check >= 0.35:
            new_xbox = is_xbox_mode()
            new_mouse = is_mouse_mode()
            if new_xbox != xbox_active:
                if new_xbox:
                    release_all_desktop()
                    release_all_mouse()
                else:
                    release_all_xbox()
                xbox_active = new_xbox
            if new_mouse != mouse_active:
                if not new_mouse:
                    release_all_mouse()
                mouse_active = new_mouse
            last_mode_check = now

        # Home/Back press-and-hold -> Ctrl+Alt+Delete
        if home_down_at is not None and not home_hold_fired and not xbox_active:
            if (now - home_down_at) >= HOME_HOLD_SEC:
                home_hold_fired = True
                tap_combo((e.KEY_LEFTCTRL, e.KEY_LEFTALT, e.KEY_DELETE))

        # Smooth brightness repeat while Anbernic + D-Pad Up/Down held
        if held_anbernic and bright_dir != 0 and now >= next_bright_repeat:
            adjust_dual_brightness(8 * bright_dir)
            next_bright_repeat = now + 0.14

        # 60 Hz Joystick Mouse cursor & scroll tick when Mouse Mode is ON
        if not xbox_active and mouse_active and (now - last_mouse_tick) >= 0.016:
            dt = min(0.05, now - last_mouse_tick)
            last_mouse_tick = now
            moved = False
            if stick_lx != 0 or stick_ly != 0:
                nx = stick_lx / 32767.0
                ny = stick_ly / 32767.0
                # Quadratic response curve: precise slow aiming, brisk full-deflection sweep
                speed = 460.0  # px/sec at full tilt (640x960 crosses smoothly in ~1.4s)
                vx = (nx * abs(nx) * 0.72 + nx * 0.28) * speed * dt
                vy = (ny * abs(ny) * 0.72 + ny * 0.28) * speed * dt
                rem_x += vx
                rem_y += vy
                ix, iy = int(rem_x), int(rem_y)
                if ix != 0:
                    rem_x -= ix
                    ui_mouse.write(e.EV_REL, e.REL_X, ix)
                    moved = True
                if iy != 0:
                    rem_y -= iy
                    ui_mouse.write(e.EV_REL, e.REL_Y, iy)
                    moved = True
            if stick_ry != 0:
                nry = stick_ry / 32767.0
                # Negative Y = stick pushed UP = scroll UP (+1)
                rem_scroll += (-nry) * 14.0 * dt
                isc = int(rem_scroll)
                if isc != 0:
                    rem_scroll -= isc
                    ui_mouse.write(e.EV_REL, e.REL_WHEEL, isc)
                    moved = True
            if moved:
                ui_mouse.syn()

        if not devs:
            devs = open_sources()
            if not devs:
                time.sleep(1)
                continue

        # Dynamic select timeout: 16 ms when joystick mouse/hold/brightness active, else 0.15s
        need_fast = (
            (not xbox_active and mouse_active and (stick_lx or stick_ly or stick_ry))
            or (home_down_at is not None and not home_hold_fired)
            or (held_anbernic and bright_dir != 0)
        )
        r, _, _ = select.select(devs, [], [], 0.016 if need_fast else 0.15)
        for fd in r:
            try:
                events = list(devs[fd].read())
            except OSError:
                try:
                    devs[fd].close()
                except Exception:
                    pass
                del devs[fd]
                continue

            xbox_dirty = False
            kbd_dirty = False
            mouse_dirty = False

            for ev in events:
                if ev.type == e.EV_KEY:
                    # 1. Track SELECT state (chord modifier OR tap to toggle Mouse Mode in Desktop)
                    if ev.code == e.BTN_SELECT:
                        if ev.value == 1:
                            held_select = True
                            select_used_chord = False
                        elif ev.value == 0:
                            if held_select and not select_used_chord and not xbox_active:
                                mouse_active = not mouse_active
                                write_text(MOUSE_FILE, "on" if mouse_active else "off")
                                if not mouse_active:
                                    release_all_mouse()
                            held_select = False
                            select_used_chord = False
                        if xbox_active:
                            ui_xbox.write(e.EV_KEY, e.BTN_SELECT, 1 if ev.value else 0)
                            xbox_dirty = True
                        continue

                    # 2. Chord: SELECT + Anbernic or SELECT + Home/Back -> Toggle Xbox <-> Desktop mode
                    if held_select and (ev.code == ANBERNIC_BTN or ev.code in HOME_BACK_BTNS) and ev.value == 1:
                        select_used_chord = True
                        anbernic_used_combo = True
                        target = "desktop" if read_text(MODE_FILE, "desktop") == "xbox" else "xbox"
                        write_text(MODE_FILE, target)
                        release_all_desktop()
                        release_all_mouse()
                        release_all_xbox()
                        xbox_active = is_xbox_mode()
                        continue

                    # 3. Anbernic button (KEY_HOME): Hold + D-Pad Up/Down = Brightness; Tap = Start Menu (Win)
                    if ev.code == ANBERNIC_BTN:
                        if ev.value == 1:
                            held_anbernic = True
                            anbernic_used_combo = False
                        elif ev.value == 0:
                            bright_dir = 0
                            if held_anbernic and not anbernic_used_combo:
                                if xbox_active:
                                    ui_xbox.write(e.EV_KEY, e.BTN_MODE, 1)
                                    ui_xbox.syn()
                                    time.sleep(0.03)
                                    ui_xbox.write(e.EV_KEY, e.BTN_MODE, 0)
                                    ui_xbox.syn()
                                else:
                                    tap_combo((e.KEY_LEFTMETA,))
                            held_anbernic = False
                            anbernic_used_combo = False
                        continue

                    # 4. Brightness chord (works in ALL modes while Anbernic button is held!)
                    if held_anbernic and ev.code in (e.BTN_DPAD_UP, e.BTN_DPAD_DOWN):
                        if ev.value == 1:
                            anbernic_used_combo = True
                            bright_dir = 1 if ev.code == e.BTN_DPAD_UP else -1
                            adjust_dual_brightness(10 * bright_dir)
                            next_bright_repeat = time.monotonic() + 0.35
                        elif ev.value == 0:
                            bright_dir = 0
                        continue

                    # 5. Home/Back hybrid button: Tap = Alt+Tab, Hold (>=0.65s) = Ctrl+Alt+Delete
                    if ev.code in HOME_BACK_BTNS:
                        if xbox_active:
                            ui_xbox.write(e.EV_KEY, e.BTN_MODE, 1 if ev.value else 0)
                            xbox_dirty = True
                        else:
                            if ev.value == 1:
                                home_down_at = time.monotonic()
                                home_hold_fired = False
                            elif ev.value == 0:
                                if home_down_at is not None and not home_hold_fired:
                                    tap_combo((e.KEY_LEFTALT, e.KEY_TAB))
                                home_down_at = None
                                home_hold_fired = False
                        continue

                    # 6. Xbox Controller Mode
                    if xbox_active:
                        if ev.code in dpad:
                            dpad[ev.code] = 1 if ev.value else 0
                            hx = dpad[e.BTN_DPAD_RIGHT] - dpad[e.BTN_DPAD_LEFT]
                            hy = dpad[e.BTN_DPAD_DOWN] - dpad[e.BTN_DPAD_UP]
                            ui_xbox.write(e.EV_ABS, e.ABS_HAT0X, hx)
                            ui_xbox.write(e.EV_ABS, e.ABS_HAT0Y, hy)
                            xbox_dirty = True
                        elif ev.code == e.BTN_TL2:
                            ui_xbox.write(e.EV_ABS, e.ABS_Z, 1023 if ev.value else 0)
                            xbox_dirty = True
                        elif ev.code == e.BTN_TR2:
                            ui_xbox.write(e.EV_ABS, e.ABS_RZ, 1023 if ev.value else 0)
                            xbox_dirty = True
                        elif ev.code in XBOX_BTN_MAP:
                            ui_xbox.write(e.EV_KEY, XBOX_BTN_MAP[ev.code], 1 if ev.value else 0)
                            xbox_dirty = True
                        continue

                    # 7. Joystick Mouse Mode click overrides (A=Left Click, B=Right Click, L3/R3=Middle)
                    if mouse_active:
                        if ev.code == e.BTN_EAST:       # A (Right) -> Left Click
                            ui_mouse.write(e.EV_KEY, e.BTN_LEFT, 1 if ev.value else 0)
                            mouse_dirty = True
                            continue
                        elif ev.code == e.BTN_SOUTH:    # B (Bottom) -> Right Click
                            ui_mouse.write(e.EV_KEY, e.BTN_RIGHT, 1 if ev.value else 0)
                            mouse_dirty = True
                            continue
                        elif ev.code in (e.BTN_THUMBL, e.BTN_THUMBR):
                            ui_mouse.write(e.EV_KEY, e.BTN_MIDDLE, 1 if ev.value else 0)
                            mouse_dirty = True
                            continue

                    # 8. Standard Desktop Keyboard mappings & Shoulder Hotkeys (L1/R1/L2/R2)
                    if ev.code in DESK_COMBO:
                        if ev.value == 1:
                            tap_combo(DESK_COMBO[ev.code])
                    elif ev.code in DESK_MAP:
                        ui_kbd.write(e.EV_KEY, DESK_MAP[ev.code], ev.value)
                        kbd_dirty = True

                elif ev.type == e.EV_ABS:
                    if ev.code in (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY):
                        # RG DS ADC sticks report inverted Y axes
                        val = norm_axis(ev.value, invert=(ev.code in (e.ABS_Y, e.ABS_RY)))
                        if ev.code == e.ABS_X:
                            stick_lx = val
                        elif ev.code == e.ABS_Y:
                            stick_ly = val
                        elif ev.code == e.ABS_RY:
                            stick_ry = val
                        if xbox_active:
                            ui_xbox.write(e.EV_ABS, ev.code, val)
                            xbox_dirty = True

            if xbox_dirty:
                ui_xbox.syn()
            if kbd_dirty:
                ui_kbd.syn()
            if mouse_dirty:
                ui_mouse.syn()


if __name__ == "__main__":
    main()
