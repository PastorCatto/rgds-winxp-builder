#!/usr/bin/env python3
"""
Anbernic RG DS Unified Gamepad Daemon (Desktop Pad2Key <-> Xbox One Controller).

Merges the RG DS's three split hardware input devices:
  - gpio-keys-control (D-Pad, A/B/X/Y, L1/R1/L2/R2, Select/Start, L3/R3)
  - adc-joystick      (Left & Right analog sticks, 15..1023)
  - adc-keys-home     (HOME / BTN_MODE)

Modes (switchable without sudo):
  1. DESKTOP mode (default): behaves like rgds-pad2key for Windows XP navigation
     (START=Win, HOME=Alt+Tab, D-Pad=Arrows, B/SOUTH=Enter, A/EAST=Esc,
      SELECT=Space, X/NORTH=Ctrl+F4, Y/WEST=Home). Xbox controller stays quiet.
  2. XBOX mode (active whenever any lockfile exists in /run/rgds-gamepad-locks/
     with a live PID, or /run/rgds-gamepad-mode == "xbox", or toggled via
     SELECT + HOME chord):
     Pauses desktop keyboard injection and emits a unified standard
     "Microsoft X-Box One pad" (045e:02ea) via uinput — works natively in
     RetroArch, DraStic, melonDS, SDL2, and Wine/Windows XP XInput games!
"""
import os
import select
import time
import evdev
from evdev import ecodes as e, UInput, AbsInfo

LOCK_DIR = "/run/rgds-gamepad-locks"
MODE_FILE = "/run/rgds-gamepad-mode"

# Hardware sources we exclusively grab so split js0/js1 never cause double inputs
SRC_NAMES = {"gpio-keys-control", "adc-joystick", "adc-keys-home"}

# Desktop mode keyboard mappings (matches Nintendo DS printed labels: A/Right=Enter, B/Bottom=Esc)
# Shoulder hotkeys are handled globally by rgds-tray.py:
#   L1=F13 (Snap Window Top), R1=F14 (Snap Window Bottom),
#   L2=F15 (Toggle Touch Keyboard), R2=F16 (Span Window Both Screens)
DESK_MAP = {
    e.BTN_DPAD_UP: e.KEY_UP,
    e.BTN_DPAD_DOWN: e.KEY_DOWN,
    e.BTN_DPAD_LEFT: e.KEY_LEFT,
    e.BTN_DPAD_RIGHT: e.KEY_RIGHT,
    e.BTN_SELECT: e.KEY_SPACE,
    e.BTN_START: e.KEY_LEFTMETA,
    e.BTN_EAST: e.KEY_ENTER,    # A (Right)  -> Enter / Confirm
    e.BTN_SOUTH: e.KEY_ESC,     # B (Bottom) -> Esc / Cancel
    e.BTN_WEST: e.KEY_HOME,
    e.BTN_TL: e.KEY_F13,        # L1 -> Send Active Window to Top Screen
    e.BTN_TR: e.KEY_F14,        # R1 -> Send Active Window to Bottom Screen
    e.BTN_TL2: e.KEY_F15,       # L2 -> Toggle Touch Keyboard
    e.BTN_TR2: e.KEY_F16,       # R2 -> Span Active Window Across Both Screens
}
DESK_COMBO = {
    e.BTN_MODE: (e.KEY_LEFTALT, e.KEY_TAB),     # HOME -> Alt+Tab
    e.KEY_HOME: (e.KEY_LEFTALT, e.KEY_TAB),     # menu key -> Alt+Tab
    e.BTN_NORTH: (e.KEY_LEFTCTRL, e.KEY_F4),    # X -> Ctrl+F4
}

# Physical RG DS buttons -> standard Linux xpad Xbox One button codes
# (RG DS DTS: B/bottom=0x130 SOUTH, A/right=0x131 EAST, X/top=0x133 NORTH, Y/left=0x134 WEST)
# Standard Xbox One (xpad): A/bottom=BTN_SOUTH(0x130), B/right=BTN_EAST(0x131),
#                           X/left=BTN_NORTH(0x133), Y/top=BTN_WEST(0x134)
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
    e.KEY_HOME: e.BTN_MODE,      # Menu   -> Xbox Guide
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


def ensure_state_dirs():
    os.makedirs(LOCK_DIR, exist_ok=True)
    os.chmod(LOCK_DIR, 0o1777)
    if not os.path.exists(MODE_FILE):
        with open(MODE_FILE, "w") as f:
            f.write("desktop\n")
        os.chmod(MODE_FILE, 0o666)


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


def read_mode_file():
    try:
        with open(MODE_FILE, "r") as f:
            return f.read().strip().lower()
    except OSError:
        return "desktop"


def write_mode_file(mode):
    try:
        with open(MODE_FILE, "w") as f:
            f.write(mode + "\n")
        os.chmod(MODE_FILE, 0o666)
    except OSError:
        pass


def is_xbox_mode():
    return has_live_locks() or read_mode_file() == "xbox"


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
    ensure_state_dirs()

    # Create virtual keyboard for Desktop Mode
    desk_keys = set(DESK_MAP.values())
    for seq in DESK_COMBO.values():
        desk_keys.update(seq)
    ui_kbd = UInput(
        {e.EV_KEY: sorted(desk_keys)},
        name="rgds-pad2key",
        vendor=0x0001,
        product=0x0001,
        version=0x0002,
    )

    # Create unified Microsoft Xbox One controller (045e:02ea) for Game/Emulator Mode
    xbox_caps = {
        e.EV_KEY: sorted(set(XBOX_BTN_MAP.values())),
        e.EV_ABS: [
            (e.ABS_X, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_Y, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_RX, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_RY, AbsInfo(0, -32768, 32767, 16, 128, 0)),
            (e.ABS_Z, AbsInfo(0, 0, 1023, 0, 0, 0)),       # LT
            (e.ABS_RZ, AbsInfo(0, 0, 1023, 0, 0, 0)),      # RT
            (e.ABS_HAT0X, AbsInfo(0, -1, 1, 0, 0, 0)),     # D-Pad X
            (e.ABS_HAT0Y, AbsInfo(0, -1, 1, 0, 0, 0)),     # D-Pad Y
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
    held_select = False
    xbox_active = is_xbox_mode()
    last_mode_check = time.monotonic()

    def release_all_desktop():
        for k in desk_keys:
            ui_kbd.write(e.EV_KEY, k, 0)
        ui_kbd.syn()

    def release_all_xbox():
        for b in set(XBOX_BTN_MAP.values()):
            ui_xbox.write(e.EV_KEY, b, 0)
        for ax in (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY, e.ABS_Z, e.ABS_RZ, e.ABS_HAT0X, e.ABS_HAT0Y):
            ui_xbox.write(e.EV_ABS, ax, 0)
        ui_xbox.syn()

    while True:
        now = time.monotonic()
        if now - last_mode_check >= 0.4:
            new_mode = is_xbox_mode()
            if new_mode != xbox_active:
                if new_mode:
                    release_all_desktop()
                else:
                    release_all_xbox()
                xbox_active = new_mode
            last_mode_check = now

        if not devs:
            devs = open_sources()
            if not devs:
                time.sleep(1)
                continue

        r, _, _ = select.select(devs, [], [], 0.4)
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

            for ev in events:
                if ev.type == e.EV_KEY:
                    if ev.code == e.BTN_SELECT:
                        held_select = (ev.value != 0)
                    # Hardware chord: SELECT + HOME toggles desktop <-> xbox mode manually!
                    if held_select and ev.code in (e.BTN_MODE, e.KEY_HOME) and ev.value == 1:
                        target = "desktop" if read_mode_file() == "xbox" else "xbox"
                        write_mode_file(target)
                        release_all_desktop()
                        release_all_xbox()
                        xbox_active = is_xbox_mode()
                        continue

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
                    else:
                        if ev.code in DESK_COMBO:
                            if ev.value == 1:
                                seq = DESK_COMBO[ev.code]
                                for k in seq:
                                    ui_kbd.write(e.EV_KEY, k, 1)
                                for k in reversed(seq):
                                    ui_kbd.write(e.EV_KEY, k, 0)
                                kbd_dirty = True
                        elif ev.code in DESK_MAP:
                            ui_kbd.write(e.EV_KEY, DESK_MAP[ev.code], ev.value)
                            kbd_dirty = True

                elif ev.type == e.EV_ABS and xbox_active:
                    if ev.code in (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY):
                        # RG DS ADC sticks report inverted Y axes relative to standard Xbox One pad
                        ui_xbox.write(e.EV_ABS, ev.code, norm_axis(ev.value, invert=(ev.code in (e.ABS_Y, e.ABS_RY))))
                        xbox_dirty = True

            if xbox_dirty:
                ui_xbox.syn()
            if kbd_dirty:
                ui_kbd.syn()


if __name__ == "__main__":
    main()
