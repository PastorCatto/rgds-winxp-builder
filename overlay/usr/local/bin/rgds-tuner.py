#!/usr/bin/env python3
"""Performance Tuner: the RG DS's processor and graphics clocks, XP style.

  rgds-tuner.py                 the window
  rgds-tuner.py --apply         put back the saved settings (session start)
  rgds-tuner.py --preset NAME   battery, balanced, performance or maximum

Writes only what etc/tmpfiles.d/rgds-console.conf and the udev rule give the
video group, and only clock steps the kernel already offers: no overclocking,
and the kernel's own temperature throttling stays in charge.
"""
import argparse
import glob
import json
import math
import os
import sys

import rgds_handheld as hw
from rgds_handheld import pygame

SIZE = (632, 416)
CPU = "/sys/devices/system/cpu"
GPU = next(iter(glob.glob("/sys/class/devfreq/*.gpu")), "/sys/class/devfreq/none")
CONFIG = os.path.expanduser("~/.config/rgds/tuner.json")
GOVERNORS = ("ondemand", "schedutil", "conservative", "performance", "powersave")
AUTO_ONLY = ("performance", "powersave")        # these ignore the other end

DARK, RIM, TICK = (18, 20, 26), (74, 80, 96), (150, 158, 176)
AMBER, CYAN, RED = (255, 170, 40), (60, 200, 255), (240, 70, 50)


def steps(path, fallback):
    values = sorted(int(v) for v in hw.read(path).split())
    return values or fallback


CPU_STEPS = steps(hw.CPUFREQ + "/scaling_available_frequencies",
                  [408000, 600000, 816000, 1104000, 1416000, 1608000, 1800000, 1992000])
GPU_STEPS = steps(GPU + "/available_frequencies",
                  [200000000, 300000000, 400000000, 600000000, 700000000, 800000000])
CORES = len(glob.glob(CPU + "/cpu[0-9]*")) or 4        # offline ones included


def nearest(values, wanted):
    return min(values, key=lambda v: abs(v - wanted))


def preset(name):
    low, high, gpu_low, gpu_high = CPU_STEPS[0], CPU_STEPS[-1], GPU_STEPS[0], GPU_STEPS[-1]
    governor = "ondemand"
    if name == "battery":
        high, gpu_high = nearest(CPU_STEPS, 1104000), nearest(GPU_STEPS, 400000000)
    elif name == "performance":
        low, gpu_low = nearest(CPU_STEPS, 1104000), nearest(GPU_STEPS, 400000000)
    elif name == "maximum":
        governor, low, gpu_low = "performance", high, gpu_high
    return {"governor": governor, "cpu_min": low, "cpu_max": high, "cores": CORES,
            "gpu_min": gpu_low, "gpu_max": gpu_high}


PRESETS = (("battery", "Battery"), ("balanced", "Balanced"),
           ("performance", "Performance"), ("maximum", "Maximum"))


def current():
    online = sum(hw.read(f"{CPU}/cpu{n}/online", "1") == "1" for n in range(CORES))
    return {"governor": hw.read(hw.CPUFREQ + "/scaling_governor", "ondemand"),
            "cpu_min": hw.number(hw.CPUFREQ + "/scaling_min_freq", CPU_STEPS[0]),
            "cpu_max": hw.number(hw.CPUFREQ + "/scaling_max_freq", CPU_STEPS[-1]),
            "cores": online,
            "gpu_min": hw.number(GPU + "/min_freq", GPU_STEPS[0]),
            "gpu_max": hw.number(GPU + "/max_freq", GPU_STEPS[-1])}


def apply(state):
    """Write the settings; True if the kernel took all of them."""
    ok = True
    for n in range(1, CORES):
        ok &= hw.write(f"{CPU}/cpu{n}/online", 1 if n < state["cores"] else 0)
    # lowest first, so that neither end is ever refused for crossing the other
    for base, low, high, floor in (
            (hw.CPUFREQ + "/scaling_", "cpu_min", "cpu_max", CPU_STEPS[0]),
            (GPU + "/", "gpu_min", "gpu_max", GPU_STEPS[0])):
        suffix = "_freq"
        ok &= hw.write(base + "min" + suffix, floor)
        ok &= hw.write(base + "max" + suffix, state[high])
        ok &= hw.write(base + "min" + suffix, min(state[low], state[high]))
    # the GPU powers off when it has nothing to draw, and a lowest speed only holds while it is on
    ok &= hw.write(GPU + "/device/power/control", "on" if state["gpu_min"] > GPU_STEPS[0] else "auto")
    ok &= hw.write(hw.CPUFREQ + "/scaling_governor", state["governor"])
    return bool(ok)


def valid(state):
    """A saved file may be old or hand-edited: keep only what the kernel offers."""
    good = preset("balanced")
    if state.get("governor") in GOVERNORS:
        good["governor"] = state["governor"]
    for key, values in (("cpu_min", CPU_STEPS), ("cpu_max", CPU_STEPS),
                        ("gpu_min", GPU_STEPS), ("gpu_max", GPU_STEPS)):
        if state.get(key) in values:
            good[key] = state[key]
    if state.get("cores") in range(1, CORES + 1):
        good["cores"] = state["cores"]
    return good


def load():
    try:
        with open(CONFIG) as f:
            data = json.load(f)
        return bool(data.get("keep")), valid(data.get("state", {}))
    except (OSError, ValueError, AttributeError, TypeError):
        return False, None


def save(keep, state):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG + ".new", "w") as f:
        json.dump({"keep": keep, "state": state}, f)
    os.replace(CONFIG + ".new", CONFIG)


class Tuner:
    def __init__(self, surface):
        self.ui = hw.Canvas(surface)
        self.readout = hw.Readout()
        self.readout.cores = [[0] * 30 for _ in range(CORES)]
        self.keep = load()[0]
        self.state = current()
        self.message = ""

    def tick(self):
        if not self.readout.update():
            return False
        self.state = current()          # the Console may have changed it
        return True

    def dial(self, x, y, radius, value, low, high, unit, label, colour, floor, ceiling):
        """A gauge of `value`, with the allowed range marked on its rim."""
        surface = self.ui.surface
        pygame.draw.circle(surface, (6, 7, 10), (x, y), radius + 4)
        pygame.draw.circle(surface, RIM, (x, y), radius + 4, 3)

        def angle(v):
            return math.radians(225 - 270 * max(0, min(1, (v - low) / (high - low))))

        def point(a, r):
            return x + math.cos(a) * r, y - math.sin(a) * r

        for i in range(21):
            a = math.radians(225 - 270 * i / 20)
            pygame.draw.line(surface, TICK, point(a, radius - (11 if i % 5 == 0 else 6)),
                             point(a, radius - 2), 2 if i % 5 == 0 else 1)
        arc = [point(angle(floor + (ceiling - floor) * i / 30), radius - 15) for i in range(31)]
        if ceiling > floor:
            pygame.draw.lines(surface, colour, False, arc, 4)
        else:
            pygame.draw.circle(surface, colour, [round(c) for c in arc[0]], 4)
        a = angle(value)
        pygame.draw.polygon(surface, RED, [point(a, radius - 8), point(a + 1.6, 5),
                                           point(a - 1.6, 5)])
        pygame.draw.circle(surface, TICK, (x, y), 7)
        self.ui.text(x, y + radius // 2 - 4, f"{value:.0f}", hw.WHITE, 18, True, "center")
        self.ui.text(x, y + radius // 2 + 13, unit, TICK, 10, anchor="center")
        self.ui.text(x, y - radius // 2 + 2, label, colour, 12, True, "center")

    def thermometer(self, x, label, degrees):
        surface = self.ui.surface
        colour = RED if degrees >= 70 else AMBER if degrees >= 60 else hw.GREEN
        top, height = 22, 92
        pygame.draw.rect(surface, RIM, (x, top, 12, height), border_radius=6)
        filled = int((height - 4) * max(0, min(1, (degrees - 20) / 75)))
        pygame.draw.rect(surface, colour, (x + 2, top + height - 2 - filled, 8, filled),
                         border_radius=4)
        self.ui.text(x + 6, 12, label, TICK, 10, anchor="center")
        self.ui.text(x + 6, top + height + 12, f"{degrees}°", colour, 12, True, "center")

    def step_slider(self, x, y, width, label, values, value, action, unit):
        ui, surface = self.ui, self.ui.surface
        ui.text(x, y, label, size=12)
        left, right = x + 62, x + width - 78
        pygame.draw.rect(surface, (196, 192, 176), (left, y - 3, right - left, 6))
        pygame.draw.rect(surface, hw.EDGE, (left, y - 3, right - left, 6), 1)
        for i in range(len(values)):
            at = left + (right - left) * i // (len(values) - 1)
            pygame.draw.line(surface, hw.EDGE, (at, y + 8), (at, y + 12))
        index = values.index(nearest(values, value))
        knob = left + (right - left) * index // (len(values) - 1)
        box = pygame.Rect(knob - 8, y - 13, 16, 26)
        pygame.draw.rect(surface, hw.PANEL, box, border_radius=3)
        pygame.draw.rect(surface, hw.EDGE, box, 1, border_radius=3)
        pygame.draw.rect(surface, hw.GREEN, (box.x + 3, box.y + 3, 10, 3))
        ui.text(x + width, y, f"{value // unit} MHz", size=12, bold=True, anchor="midright")
        ui.sliders.append((pygame.Rect(left - 12, y - 17, right - left + 24, 34),
                           action, left, right))

    def draw(self):
        ui, state = self.ui, self.state
        ui.start()
        pygame.draw.rect(ui.surface, DARK, (0, 0, SIZE[0], 148))
        self.dial(86, 74, 64, self.readout.sensors.cpu_ghz() * 1000, 0, 2000, "MHz", "CPU",
                  AMBER, state["cpu_min"] / 1000, state["cpu_max"] / 1000)
        self.dial(238, 74, 64, self.readout.sensors.gpu_mhz(), 0, 800, "MHz", "GPU",
                  CYAN, state["gpu_min"] / 1e6, state["gpu_max"] / 1e6)
        self.thermometer(330, "CPU", self.readout.temps.get("cpu", 0))
        self.thermometer(366, "GPU", self.readout.temps.get("gpu", 0))
        ui.text(404, 14, "CORES", TICK, 10)
        for n in range(CORES):
            y = 30 + n * 23
            online = n < state["cores"]
            ui.text(404, y + 7, str(n), TICK, 11)
            for i in range(20):
                lit = online and i < round(self.readout.cores[n][-1] * 20)
                colour = (RED if i > 16 else AMBER if i > 12 else hw.GREEN) if lit else (40, 44, 56)
                pygame.draw.rect(ui.surface, colour, (420 + i * 10, y, 7, 14))
        ui.text(404, 130, f"{self.readout.available / 1024:.1f} GB free", TICK, 11)
        ui.text(618, 130, f"Battery {self.readout.battery}%", TICK, 11, anchor="midright")

        chosen = next((k for k, _ in PRESETS if preset(k) == state), None)
        for i, (key, label) in enumerate(PRESETS):
            on = key == chosen
            ui.button((8 + i * 155, 156, 151, 34), label, "preset", key,
                      fill=hw.ORANGE if on else hw.PANEL)

        ui.group((8, 204, 304, 176), "Processor")
        self.step_slider(20, 232, 280, "Lowest", CPU_STEPS, state["cpu_min"], "cpu_min", 1000)
        self.step_slider(20, 270, 280, "Highest", CPU_STEPS, state["cpu_max"], "cpu_max", 1000)
        for i, name in enumerate(GOVERNORS):
            row, column = divmod(i, 3)
            ui.button((20 + column * 95, 292 + row * 30, 91, 26), name, "governor", name,
                      fill=hw.ORANGE if state["governor"] == name else hw.PANEL, size=11)
        ui.text(20, 366, "Cores", size=12)
        for n in range(1, CORES + 1):
            ui.button((68 + (n - 1) * 36, 354, 32, 22), str(n), "cores", n,
                      fill=hw.ORANGE if state["cores"] == n else hw.PANEL, size=11)

        ui.group((320, 204, 304, 176), "Graphics")
        self.step_slider(332, 232, 280, "Lowest", GPU_STEPS, state["gpu_min"], "gpu_min", 1000000)
        self.step_slider(332, 270, 280, "Highest", GPU_STEPS, state["gpu_max"], "gpu_max", 1000000)
        for i, line in enumerate(("It speeds up when it has work to do.",
                                  "Raising Lowest keeps it awake, which",
                                  "uses more battery. Heat slows it.")):
            ui.text(332, 306 + i * 18, line, hw.MUTED, 12)

        box = pygame.Rect(10, 392, 16, 16)
        pygame.draw.rect(ui.surface, hw.PANEL, box)
        pygame.draw.rect(ui.surface, hw.EDGE, box, 1)
        if self.keep:
            pygame.draw.lines(ui.surface, hw.BLUE, False,
                              [(13, 400), (17, 404), (23, 395)], 3)
        label = ui.text(32, 400, "Keep these settings after a restart", size=12)
        ui.hit((10, 386, label.right - 6, 28), "keep")
        ui.text(624, 400, self.message, hw.MUTED, 11, anchor="midright", width=300)

    def act(self, action, value):
        state = dict(self.state)
        if action == "preset":
            state = preset(value)
        elif action == "governor":
            state["governor"] = value
        elif action == "cores":
            state["cores"] = value
        elif action in ("cpu_min", "cpu_max", "gpu_min", "gpu_max"):
            values = CPU_STEPS if action.startswith("cpu") else GPU_STEPS
            picked = values[round(value * (len(values) - 1))]
            state[action] = picked
            # moving one end past the other takes the other along
            other = action[:4] + ("max" if action.endswith("min") else "min")
            state[other] = (max if action.endswith("min") else min)(state[other], picked)
        elif action == "keep":
            self.keep = not self.keep
        else:
            return
        changed = state != self.state
        if changed:
            self.message = "" if apply(state) else "The system refused some settings."
            self.state = current()
        if changed or action == "keep":
            save(self.keep, self.state)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--preset", choices=[k for k, _ in PRESETS])
    parser.add_argument("--screenshot", metavar="FILE")
    args = parser.parse_args()
    if args.apply:
        keep, state = load()
        return 0 if not (keep and state) or apply(state) else 1
    if args.preset:
        return 0 if apply(preset(args.preset)) else 1

    pygame.display.init()
    pygame.font.init()
    hw.window_icon("powercfg.cpl")
    pygame.display.set_caption("Performance Tuner")
    surface = pygame.display.set_mode(SIZE)
    tuner = Tuner(surface)
    if args.screenshot:
        tuner.draw()
        pygame.image.save(surface, args.screenshot)
        return 0

    clock, redraw = pygame.time.Clock(), True
    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return 0
            action = tuner.ui.event(event)
            if action:
                tuner.act(*action)
                redraw = True
            elif event.type == pygame.WINDOWEXPOSED:
                redraw = True
        if tuner.tick() or redraw:
            tuner.draw()
            pygame.display.flip()
            redraw = False
        clock.tick(30)


if __name__ == "__main__":
    sys.exit(main())
