#!/usr/bin/env python3
"""
Anbernic RG DS dual touchscreen -> dual absolute pointer bridge (uinput).

Why: Wine 11's winex11.so hooks XI2 DirectTouch (XI_TouchBegin/Update/End) and
mis-maps touch coordinates when two touchscreens are mapped across a dual-display
stack whose primary monitor is at a non-zero offset (DSI-1 @ +0+480), even though
the X11 mouse cursor maps accurately.

By grabbing both Goodix GT911 touchscreens and re-emitting each as a distinct
pure absolute pointer device (`rgds-pointer-top` and `rgds-pointer-bottom`, with
ABS_X/ABS_Y + BTN_LEFT/BTN_RIGHT and NO BTN_TOUCH/ABS_MT_*):
  - Xorg/libinput maps each pointer 1:1 to its own output (`DSI-2` / `DSI-1`)
  - Wine & XP Explorer receive standard exact mouse clicks/drags on BOTH screens
  - Long-press (~650ms without moving) triggers right-click (BTN_RIGHT) for XP menus!
"""
import os
import select
import sys
import time
import evdev
from evdev import AbsInfo, UInput, ecodes as e

LONG_PRESS_SEC = 0.65
LONG_PRESS_MOVE_PX = 18

DEVICES_SPEC = [
    ("rgds-pointer-top", "/dev/input/rgds-touch-top"),
    ("rgds-pointer-bottom", "/dev/input/rgds-touch-bottom"),
]


def make_pointer(name: str, max_x: int = 639, max_y: int = 479) -> UInput:
    cap = {
        e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT],
        e.EV_ABS: [
            (e.ABS_X, AbsInfo(value=0, min=0, max=max_x, fuzz=0, flat=0, resolution=0)),
            (e.ABS_Y, AbsInfo(value=0, min=0, max=max_y, fuzz=0, flat=0, resolution=0)),
        ],
    }
    return UInput(cap, name=name)


def open_sources():
    active = {}
    for ui_name, sym_path in DEVICES_SPEC:
        if not os.path.exists(sym_path):
            continue
        try:
            dev = evdev.InputDevice(sym_path)
            dev.grab()
        except OSError as exc:
            print(f"rgds-touch2mouse: could not open/grab {sym_path}: {exc}", file=sys.stderr, flush=True)
            continue
        abs_caps = dict(dev.capabilities().get(e.EV_ABS, []))
        max_x = abs_caps[e.ABS_X].max if e.ABS_X in abs_caps else 639
        max_y = abs_caps[e.ABS_Y].max if e.ABS_Y in abs_caps else 479
        ui = make_pointer(ui_name, max_x=max_x, max_y=max_y)
        active[dev.fd] = {
            "name": ui_name,
            "dev": dev,
            "ui": ui,
            "x": 0,
            "y": 0,
            "down": False,
            "down_time": 0.0,
            "down_x": 0,
            "down_y": 0,
            "right_sent": False,
            "pending_down": False,
            "pending_up": False,
            "moved": False,
        }
        print(f"rgds-touch2mouse: bridged {sym_path} ({dev.path}, 0..{max_x}x0..{max_y}) -> {ui_name}", flush=True)
    return active


def main():
    sources = {}
    while not sources:
        sources = open_sources()
        if not sources:
            time.sleep(1.0)

    while True:
        r, _, _ = select.select(list(sources.keys()), [], [], 0.05)
        now = time.monotonic()

        for fd in r:
            st = sources[fd]
            ui = st["ui"]
            try:
                events = list(st["dev"].read())
            except OSError:
                continue

            for ev in events:
                if ev.type == e.EV_ABS:
                    if ev.code in (e.ABS_X, e.ABS_MT_POSITION_X):
                        st["x"] = ev.value
                        st["moved"] = True
                    elif ev.code in (e.ABS_Y, e.ABS_MT_POSITION_Y):
                        st["y"] = ev.value
                        st["moved"] = True
                elif ev.type == e.EV_KEY and ev.code == e.BTN_TOUCH:
                    if ev.value == 1:
                        st["pending_down"] = True
                    elif ev.value == 0:
                        st["pending_up"] = True
                elif ev.type == e.EV_SYN and ev.code == e.SYN_REPORT:
                    if st["pending_down"]:
                        st["pending_down"] = False
                        st["down"] = True
                        st["right_sent"] = False
                        st["down_time"] = now
                        st["down_x"] = st["x"]
                        st["down_y"] = st["y"]
                        ui.write(e.EV_ABS, e.ABS_X, st["x"])
                        ui.write(e.EV_ABS, e.ABS_Y, st["y"])
                        ui.syn()
                        ui.write(e.EV_KEY, e.BTN_LEFT, 1)
                        ui.syn()
                        st["moved"] = False
                    elif st["pending_up"]:
                        st["pending_up"] = False
                        if st["down"]:
                            st["down"] = False
                            if not st["right_sent"]:
                                ui.write(e.EV_KEY, e.BTN_LEFT, 0)
                                ui.syn()
                    elif st["down"] and st["moved"]:
                        st["moved"] = False
                        ui.write(e.EV_ABS, e.ABS_X, st["x"])
                        ui.write(e.EV_ABS, e.ABS_Y, st["y"])
                        ui.syn()

        # Check for long-press right-click while finger held still
        for st in sources.values():
            if st["down"] and not st["right_sent"]:
                dx = abs(st["x"] - st["down_x"])
                dy = abs(st["y"] - st["down_y"])
                if dx <= LONG_PRESS_MOVE_PX and dy <= LONG_PRESS_MOVE_PX:
                    if (now - st["down_time"]) >= LONG_PRESS_SEC:
                        st["right_sent"] = True
                        ui = st["ui"]
                        ui.write(e.EV_KEY, e.BTN_LEFT, 0)
                        ui.syn()
                        ui.write(e.EV_KEY, e.BTN_RIGHT, 1)
                        ui.syn()
                        ui.write(e.EV_KEY, e.BTN_RIGHT, 0)
                        ui.syn()


if __name__ == "__main__":
    main()
