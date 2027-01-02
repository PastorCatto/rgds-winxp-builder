#!/usr/bin/env python3
"""Handheld Console: what the RG DS is doing, and the controls for it.

    rgds-console.py                 the window
    rgds-console.py --bottom-off    bottom screen off until it is tapped
    rgds-console.py --screenshot F  draw one tab (--tab N) to F and exit
"""
import argparse
import os
import subprocess
import sys

import rgds_handheld as hw
from rgds_handheld import pygame

SIZE = (632, 416)
TABS = ("Performance", "Screens", "Processes", "Power")


class Console:
    def __init__(self, surface):
        self.ui = hw.Canvas(surface)
        self.readout = hw.Readout()
        self.processes = hw.Processes()
        self.rows, self.count = self.processes.top()
        self.tab = 0
        self.message = ""

    def tick(self):
        if not self.readout.update():
            return False
        self.rows, self.count = self.processes.top(11)
        return True

    def draw(self):
        ui = self.ui
        ui.start()
        ui.tabs(8, TABS, self.tab)
        (self.performance, self.screens, self.process_list, self.power)[self.tab]()
        r = self.readout
        used = (r.total - r.available) * 100 // max(1, r.total)
        status = self.message or f"Processes: {self.count}    CPU: {r.load:.0%}    RAM: {used}%"
        pygame.draw.line(ui.surface, (190, 186, 168), (0, 392), (SIZE[0], 392))
        ui.text(12, 404, status, size=11)

    def performance(self):
        ui, r = self.ui, self.readout
        speed = f"{r.sensors.cpu_ghz():.2f} GHz"
        for core, history in enumerate(r.cores[:4]):
            ui.graph((8 + core * 156, 46, 148, 96), f"CPU {core}", speed, history)
        ui.group((8, 160, 304, 104), "Memory")
        for row, (key, value) in enumerate((("Total", r.total), ("In use", r.total - r.available),
                                            ("Available", r.available))):
            ui.text(24, 184 + row * 28, key)
            ui.text(296, 184 + row * 28, f"{value} MB", anchor="midright")
        ui.group((320, 160, 304, 104), "Temperatures and GPU")
        for row, (key, value) in enumerate((("CPU", f"{r.temps.get('cpu', 0)} °C"),
                                            ("GPU", f"{r.temps.get('gpu', 0)} °C"),
                                            ("GPU speed", f"{r.sensors.gpu_mhz()} MHz"))):
            ui.text(336, 184 + row * 28, key)
            ui.text(608, 184 + row * 28, value, anchor="midright")
        ui.group((8, 286, 616, 92), "CPU speed")
        current = hw.cpu_mode()
        for index, (mode, label) in enumerate(hw.MODES):
            ui.radio(28 + index * 200, 320, label, mode == current, "cpu", mode)
        notes = {"saver": "Holds the CPU at 1.1 GHz or less.",
                 "auto": "Speeds up when needed.",
                 "full": "Always at top speed: warmer, shorter battery life."}
        ui.text(28, 356, notes[current], hw.MUTED, 11)

    def screens(self):
        ui = self.ui
        ui.group((8, 56, 616, 124), "Brightness")
        ui.slider(28, 96, 572, "Top screen", hw.brightness("top"), "top")
        ui.slider(28, 144, 572, "Bottom screen", hw.brightness("bottom"), "bottom")
        ui.group((8, 204, 616, 108), "Power saving")
        ui.button((28, 228, 260, 48), "Bottom screen off", "bottom-off", size=14)
        ui.text(308, 252, "Tap the bottom screen to turn it back on.", hw.MUTED, 11)

    def process_list(self):
        ui = self.ui
        pygame.draw.rect(ui.surface, hw.PANEL, (8, 46, 616, 338))
        pygame.draw.rect(ui.surface, hw.EDGE, (8, 46, 616, 338), 1)
        for x, name, anchor in ((18, "Name", "midleft"), (392, "Process ID", "midright"),
                                (500, "CPU", "midright"), (612, "Memory", "midright")):
            ui.text(x, 60, name, hw.BLUE, 12, True, anchor)
        for row, (name, pid, busy, megabytes) in enumerate(self.rows):
            y = 86 + row * 27
            ui.text(18, y, name, width=280)
            ui.text(392, y, str(pid), anchor="midright")
            ui.text(500, y, f"{busy:.0f}%", anchor="midright")
            ui.text(612, y, f"{megabytes} MB", anchor="midright")

    def power(self):
        ui, r = self.ui, self.readout
        ui.group((8, 56, 616, 112), "Battery")
        ui.text(28, 90, f"{r.battery}%", size=28, bold=True)
        ui.text(130, 90, r.charge)
        pygame.draw.rect(ui.surface, hw.PANEL, (28, 126, 576, 22))
        pygame.draw.rect(ui.surface, hw.GREEN, (30, 128, int(572 * r.battery / 100), 18))
        pygame.draw.rect(ui.surface, hw.EDGE, (28, 126, 576, 22), 1)
        ui.group((8, 192, 616, 76), "Sound")
        ui.slider(28, 232, 572, "Volume", r.volume, "volume")

    def act(self, action, value):
        self.message = ""
        if action == "tab":
            self.tab = value
        elif action == "cpu":
            if not hw.set_cpu_mode(value):
                self.message = "Not allowed to change the CPU speed."
        elif action in ("top", "bottom"):
            hw.set_brightness(action, value)
        elif action == "volume":
            self.readout.volume = value
            hw.set_volume(value)
        elif action == "bottom-off":
            subprocess.Popen([sys.executable, os.path.abspath(__file__), "--bottom-off"],
                             start_new_session=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--bottom-off", action="store_true")
    parser.add_argument("--screenshot", metavar="FILE")
    parser.add_argument("--tab", type=int, default=0)
    args = parser.parse_args()
    if args.bottom_off:
        return hw.bottom_off_until_touched()

    if args.screenshot:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    else:
        os.environ.setdefault("SDL_VIDEODRIVER", "x11")
    pygame.display.init()
    pygame.font.init()
    hw.window_icon("taskmgr.exe")
    pygame.display.set_caption("Handheld Console")
    surface = pygame.display.set_mode(SIZE)
    console = Console(surface)
    console.tab = args.tab
    if args.screenshot:
        console.draw()
        pygame.image.save(surface, args.screenshot)
        return 0

    dirty = True
    while True:
        dirty = console.tick() or dirty
        if dirty:
            console.draw()
            pygame.display.flip()
            dirty = False
        for event in [pygame.event.wait(100)] + pygame.event.get():
            if event.type == pygame.QUIT:
                return 0
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return 0
                if event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    step = 1 if event.key == pygame.K_RIGHT else -1
                    console.tab = (console.tab + step) % len(TABS)
                    dirty = True
            wanted = console.ui.event(event)
            if wanted:
                console.act(*wanted)
                dirty = True
            elif event.type == pygame.WINDOWEXPOSED:
                dirty = True


if __name__ == "__main__":
    sys.exit(main())
