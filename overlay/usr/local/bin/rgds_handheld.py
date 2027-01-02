"""What the Handheld Console and Crate share on the RG DS.

Sensors and controls read and write sysfs (etc/udev/rules.d/90-rgds-console.rules
and etc/tmpfiles.d/rgds-console.conf give the video group the writable files).
The widgets are a small XP-era look drawn with pygame; touch arrives as the
mouse.
"""
import glob
import io
import os
import signal
import struct
import subprocess
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

FACE, PANEL, EDGE, INK = (236, 233, 216), (252, 251, 245), (112, 120, 140), (24, 24, 28)
BLUE, ORANGE, GREEN, GRID = (36, 94, 220), (236, 140, 32), (70, 220, 90), (20, 74, 34)
MUTED, SELECT, WHITE = (100, 100, 108), (49, 106, 197), (255, 255, 255)
FONTS = "/usr/share/fonts/truetype/"

# dsi@fe060000 is the bottom panel (backlight0), dsi@fe070000 the top one
BACKLIGHT = {"top": "/sys/class/backlight/backlight1",
             "bottom": "/sys/class/backlight/backlight0"}
CPUFREQ = "/sys/devices/system/cpu/cpufreq/policy0"
SAVER_KHZ = 1104000
MODES = (("saver", "Battery saver"), ("auto", "Automatic"), ("full", "Full speed"))


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def number(path, default=0):
    try:
        return int(read(path))
    except ValueError:
        return default


def write(path, value):
    try:
        with open(path, "w") as f:
            f.write(str(value))
        return True
    except OSError:
        return False


class Sensors:
    """Readings, with CPU load worked out from one call to the next."""

    def __init__(self):
        self.last = {}
        self.load()

    def load(self):
        """Busy fraction of each core since the last call."""
        loads = []
        for line in read("/proc/stat").splitlines():
            name, *fields = line.split()
            if not (name.startswith("cpu") and name[3:].isdigit()):
                continue
            values = [int(v) for v in fields[:8]]
            total, idle = sum(values), values[3] + values[4]
            before = self.last.get(name, (total, idle))
            self.last[name] = (total, idle)
            spent = total - before[0]
            loads.append(1 - (idle - before[1]) / spent if spent else 0)
        return loads

    @staticmethod
    def cpu_ghz():
        return number(CPUFREQ + "/scaling_cur_freq") / 1e6

    @staticmethod
    def gpu_mhz():
        paths = glob.glob("/sys/class/devfreq/*.gpu/cur_freq")
        return number(paths[0]) // 1000000 if paths else 0

    @staticmethod
    def gpu_fraction():
        paths = glob.glob("/sys/class/devfreq/*.gpu")
        top = number(paths[0] + "/max_freq") if paths else 0
        return number(paths[0] + "/cur_freq") / top if top else 0

    @staticmethod
    def temps():
        found = {}
        for zone in glob.glob("/sys/class/thermal/thermal_zone*"):
            found[read(zone + "/type").replace("-thermal", "")] = number(zone + "/temp") // 1000
        return found

    @staticmethod
    def memory():
        """(total, available) in MB."""
        values = {}
        for line in read("/proc/meminfo").splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.split()[0]) // 1024
        return values.get("MemTotal", 0), values.get("MemAvailable", 0)

    @staticmethod
    def battery():
        base = "/sys/class/power_supply/rk817-battery/"
        return number(base + "capacity"), read(base + "status", "Unknown")


class Processes:
    def __init__(self):
        self.last, self.when = {}, 0

    def top(self, count=10):
        """[(name, pid, percent of one core, MB)], busiest first."""
        now, tick = time.monotonic(), os.sysconf("SC_CLK_TCK")
        page = os.sysconf("SC_PAGE_SIZE")
        rows, seen = [], {}
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            stat = read(f"/proc/{entry}/stat")
            if ")" not in stat:
                continue
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            fields = stat[stat.rindex(")") + 2:].split()
            used, resident = int(fields[11]) + int(fields[12]), int(fields[21])
            seen[entry] = used
            busy = 0
            if self.when and entry in self.last:
                busy = (used - self.last[entry]) / tick / (now - self.when) * 100
            if resident:
                rows.append((name, int(entry), busy, resident * page // 1048576))
        self.last, self.when = seen, now
        rows.sort(key=lambda r: (-round(r[2]), -r[3]))
        return rows[:count], len(rows)


def brightness(screen):
    base = BACKLIGHT[screen]
    top = number(base + "/max_brightness")
    return number(base + "/brightness") / top if top else 0


def set_brightness(screen, fraction):
    base = BACKLIGHT[screen]
    # never black: screen_power() is how a screen is turned off
    write(base + "/brightness",
          round(max(0.05, min(1, fraction)) * number(base + "/max_brightness")))


def screen_on(screen):
    return number(BACKLIGHT[screen] + "/bl_power") == 0


def screen_power(screen, on):
    return write(BACKLIGHT[screen] + "/bl_power", 0 if on else 4)


def cpu_mode():
    if read(CPUFREQ + "/scaling_governor") == "performance":
        return "full"
    top = number(CPUFREQ + "/cpuinfo_max_freq")
    return "saver" if number(CPUFREQ + "/scaling_max_freq") < top else "auto"


def set_cpu_mode(mode):
    top = number(CPUFREQ + "/cpuinfo_max_freq")
    write(CPUFREQ + "/scaling_governor", "performance" if mode == "full" else "ondemand")
    return write(CPUFREQ + "/scaling_max_freq", SAVER_KHZ if mode == "saver" else top)


def volume():
    try:
        out = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                             capture_output=True, text=True, timeout=3).stdout.split()
        return float(out[1])
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def set_volume(fraction):
    try:
        subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@",
                        f"{max(0, min(1, fraction)):.2f}"], timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        pass


def bottom_off_until_touched():
    """Turn the bottom screen off; the next tap on it turns it back on.

    The tap is taken from XP, so it does not also click what is under it.
    """
    import evdev
    device = None
    for path in evdev.list_devices():
        candidate = evdev.InputDevice(path)
        if candidate.name == "rgds-pointer-bottom":
            device = candidate
            break
        candidate.close()
    if not device:
        print("no bottom touch device", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        time.sleep(0.5)                 # let the finger that asked for this lift
        try:
            list(device.read())
        except BlockingIOError:
            pass
        if not screen_power("bottom", False):
            return 1
        device.grab()
        pressed = False
        for event in device.read_loop():
            if event.type == evdev.ecodes.EV_KEY:
                if event.value:
                    pressed = True
                elif pressed:
                    return 0
    finally:
        screen_power("bottom", True)


def xp_file(name):
    """A file of the user's own XP, in the prefix this session runs in."""
    prefix = os.environ.get("WINEPREFIX") or os.path.expanduser("~/win4wine/.local/shared")
    for folder in ("syswow64", "system32"):
        path = os.path.join(prefix, "drive_c/windows", folder, name)
        if os.path.isfile(path):
            return path
    return None


def first_icon(data, size=32):
    """The first icon in a Windows program's resources, as the bytes of a .ico."""
    def u16(at):
        return struct.unpack_from("<H", data, at)[0]

    def u32(at):
        return struct.unpack_from("<I", data, at)[0]

    pe = u32(0x3C)
    optional = pe + 24
    table = optional + (96 if u16(optional) == 0x10B else 112)
    sections = [struct.unpack_from("<IIII", data, optional + u16(pe + 20) + i * 40 + 8)
                for i in range(u16(pe + 6))]

    def offset(rva):
        for virtual_size, address, raw_size, raw in sections:
            if address <= rva < address + max(virtual_size, raw_size):
                return raw + rva - address
        raise ValueError("address outside the file")

    resources = offset(u32(table + 16))

    def entries(at):
        count = u16(at + 12) + u16(at + 14)
        return [(u32(at + 16 + i * 8), u32(at + 20 + i * 8)) for i in range(count)]

    def below(entry):
        return resources + (entry & 0x7FFFFFFF)

    def leaf(entry):
        while entry & 0x80000000:               # down to the first language
            entry = entries(below(entry))[0][1]
        rva, length = struct.unpack_from("<II", data, resources + entry)
        return data[offset(rva):offset(rva) + length]

    types = dict(entries(resources))
    group = leaf(entries(below(types[14]))[0][1])           # RT_GROUP_ICON
    images = [struct.unpack_from("<BBBBHHIH", group, 6 + i * 14) for i in range(u16_of(group, 4))]
    best = max(images, key=lambda i: ((i[0] or 256) == size, i[5], i[0] or 256))
    width, height, colours, _, planes, bits, _, number = best
    image = leaf(dict(entries(below(types[3])))[number])    # RT_ICON
    return (struct.pack("<HHHBBBBHHII", 0, 1, 1, width, height, colours, 0, planes, bits,
                        len(image), 22) + image)


def u16_of(data, at):
    return struct.unpack_from("<H", data, at)[0]


def window_icon(name):
    """Give the window the icon of an XP program; without one, SDL's stays."""
    path = xp_file(name)
    if not path:
        return
    try:
        with open(path, "rb") as f:
            ico = first_icon(f.read())
        image = pygame.image.load(io.BytesIO(ico), "icon.ico")
        icon = pygame.Surface(image.get_size(), pygame.SRCALPHA)
        icon.blit(image, (0, 0))
        # XP's shell draws a blank icon for a 32-pixel one from an X11 window
        pygame.display.set_icon(pygame.transform.scale(icon, (64, 64)))
    except (OSError, ValueError, KeyError, IndexError, struct.error, pygame.error) as error:
        print(f"no icon from {name}: {error}", file=sys.stderr)


class Canvas:
    """Draws widgets on a surface and remembers where each one is."""

    def __init__(self, surface):
        self.surface = surface
        self.fonts = {}
        self.hits = []              # (rect, action, value), rebuilt by each draw
        self.sliders = []           # (rect, action, left, right)
        self.dragging = None

    def start(self, colour=FACE):
        self.hits, self.sliders = [], []
        self.surface.fill(colour)

    def font(self, size, bold=False):
        if (size, bold) not in self.fonts:
            name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
            path = FONTS + "dejavu/" + name
            self.fonts[size, bold] = pygame.font.Font(path if os.path.isfile(path) else None, size)
        return self.fonts[size, bold]

    def text(self, x, y, string, colour=INK, size=13, bold=False, anchor="midleft", width=None):
        font = self.font(size, bold)
        if width and font.size(string)[0] > width:
            while string and font.size(string + "…")[0] > width:
                string = string[:-1]
            string += "…"
        image = font.render(string, True, colour)
        rect = image.get_rect(**{anchor: (x, y)})
        self.surface.blit(image, rect)
        return rect

    def hit(self, box, action, value=None):
        self.hits.append((pygame.Rect(box), action, value))

    def button(self, box, label, action, value=None, fill=PANEL, colour=INK, size=13):
        box = pygame.Rect(box)
        pygame.draw.rect(self.surface, fill, box, border_radius=4)
        pygame.draw.rect(self.surface, EDGE, box, 1, border_radius=4)
        self.text(box.centerx, box.centery, label, colour, size, True, "center", box.w - 6)
        self.hit(box, action, value)

    def tabs(self, y, names, current, width=104):
        pygame.draw.line(self.surface, EDGE, (0, y + 28), (self.surface.get_width(), y + 28))
        for index, name in enumerate(names):
            box = pygame.Rect(8 + index * width, y + (0 if index == current else 3),
                              width - 4, 29 if index == current else 25)
            pygame.draw.rect(self.surface, PANEL if index == current else FACE, box,
                             border_top_left_radius=4, border_top_right_radius=4)
            pygame.draw.rect(self.surface, EDGE, box, 1,
                             border_top_left_radius=4, border_top_right_radius=4)
            if index == current:
                pygame.draw.rect(self.surface, ORANGE, (box.x + 2, box.y + 1, box.w - 4, 3))
            self.text(box.centerx, box.centery + 1, name, INK, 13, index == current, "center")
            self.hit(box, "tab", index)

    def group(self, box, label):
        box = pygame.Rect(box)
        pygame.draw.rect(self.surface, (190, 186, 168), box, 1, border_radius=5)
        width = self.font(13, True).size(label)[0]
        pygame.draw.rect(self.surface, FACE, (box.x + 8, box.y - 7, width + 8, 14))
        self.text(box.x + 12, box.y, label, BLUE, 13, True)

    def graph(self, box, label, value, history):
        box = pygame.Rect(box)
        pygame.draw.rect(self.surface, (0, 0, 0), box)
        for x in range(box.x + 14, box.right - 1, 14):
            pygame.draw.line(self.surface, GRID, (x, box.y), (x, box.bottom - 1))
        for y in range(box.y + 14, box.bottom - 1, 14):
            pygame.draw.line(self.surface, GRID, (box.x, y), (box.right - 1, y))
        if len(history) > 1:
            step = (box.w - 3) / (len(history) - 1)
            points = [(box.x + 1 + i * step, box.bottom - 2 - p * (box.h - 22))
                      for i, p in enumerate(history)]
            pygame.draw.lines(self.surface, GREEN, False, points, 2)
        pygame.draw.rect(self.surface, EDGE, box, 1)
        self.text(box.x + 5, box.y + 9, label, GREEN, 11)
        self.text(box.right - 5, box.y + 9, value, GREEN, 11, anchor="midright")

    def slider(self, x, y, width, label, fraction, action):
        self.text(x, y, label)
        left, right = x + 104, x + width - 52
        pygame.draw.rect(self.surface, (196, 192, 176), (left, y - 3, right - left, 6))
        pygame.draw.rect(self.surface, EDGE, (left, y - 3, right - left, 6), 1)
        knob = left + int((right - left) * max(0, min(1, fraction)))
        box = pygame.Rect(knob - 8, y - 13, 16, 26)
        pygame.draw.rect(self.surface, PANEL, box, border_radius=3)
        pygame.draw.rect(self.surface, EDGE, box, 1, border_radius=3)
        pygame.draw.rect(self.surface, GREEN, (box.x + 3, box.y + 3, 10, 3))
        self.text(x + width, y, f"{round(fraction * 100)}%", anchor="midright")
        self.sliders.append((pygame.Rect(left - 12, y - 17, right - left + 24, 34),
                             action, left, right))

    def radio(self, x, y, label, on, action, value=None):
        pygame.draw.circle(self.surface, PANEL, (x + 8, y), 8)
        pygame.draw.circle(self.surface, EDGE, (x + 8, y), 8, 1)
        if on:
            pygame.draw.circle(self.surface, GREEN, (x + 8, y), 4)
        rect = self.text(x + 22, y, label)
        self.hit((x, y - 14, rect.right - x + 8, 28), action, value)

    def event(self, event):
        """The action a mouse event stands for, as (action, value), or None."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
            for rect, action, left, right in self.sliders:
                if rect.collidepoint(event.pos):
                    self.dragging = (action, left, right)
                    return action, max(0, min(1, (event.pos[0] - left) / (right - left)))
            for rect, action, value in reversed(self.hits):
                if rect.collidepoint(event.pos):
                    if event.button == 3:
                        return ("menu", value) if action == "game" else None
                    return action, value
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            action, left, right = self.dragging
            return action, max(0, min(1, (event.pos[0] - left) / (right - left)))
        elif event.type == pygame.MOUSEBUTTONUP:
            self.dragging = None
        return None


class Readout:
    """Sensor values and their recent history, refreshed once a second."""

    def __init__(self):
        self.sensors = Sensors()
        self.cores = [[0] * 30 for _ in range(os.cpu_count() or 4)]
        self.cpu, self.gpu = [0] * 30, [0] * 30
        self.when = 0
        self.volume = volume()
        self.update(force=True)

    def update(self, force=False):
        if not force and time.monotonic() - self.when < 1:
            return False
        self.when = time.monotonic()
        loads = self.sensors.load()
        for history, load in zip(self.cores, loads):
            history[:] = history[1:] + [load]
        self.load = sum(loads) / len(loads) if loads else 0
        self.cpu = self.cpu[1:] + [self.load]
        self.gpu = self.gpu[1:] + [self.sensors.gpu_fraction()]
        self.temps = self.sensors.temps()
        self.total, self.available = self.sensors.memory()
        self.battery, self.charge = self.sensors.battery()
        return True
