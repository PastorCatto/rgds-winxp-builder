#!/usr/bin/env python3
"""Crate: a small game library for the RG DS, over several emulators.

Games are files in ~/ROMs/<platform>. Each platform uses the first of its
emulators that is installed; a game's Properties can pick another, and what the
bottom screen does while it runs.

    rgds-crate.py                   the window
    rgds-crate.py --play FILE       start one game and exit when it ends
    rgds-crate.py --screenshot F    draw the window to F (--tab N) and exit
"""
import argparse
import colorsys
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import zipfile
import zlib

import rgds_handheld as hw
from rgds_handheld import pygame

HOME = os.path.expanduser("~")
ROMS = os.path.join(HOME, "ROMs")
CONFIG = os.path.join(HOME, ".config/crate/config.json")
PLAYED = os.path.join(HOME, ".local/share/crate/played.json")
CACHE = os.path.join(HOME, ".cache/crate")
M64P = "/opt/rgds/mupen64plus"
DSPERATE = "/opt/rgds/dsperate/dsperate"
DSPERATE_INI = os.path.join(HOME, ".config/crate/dsperate.ini")
# Select+Start quits, as in the other emulators; the file is the user's to change
DSPERATE_DEFAULTS = ("[padhotkeys]\nmodifier = back\nquit = mod+start\npause = mod+x\n"
                     "layout_prev = none\nlayout_next = none\n")
CORE_DIRS = (os.path.join(HOME, ".config/retroarch/cores"),
             "/usr/lib/aarch64-linux-gnu/libretro", "/usr/lib/x86_64-linux-gnu/libretro")
DRASTIC = (os.path.join(HOME, "drastic/drastic"),
           os.path.join(HOME, ".local/share/crate/drastic/drastic"))

SIZE = (632, 416)
ONE_SCREEN, DUAL = ("controls", "off"), ("both",)
LAYOUTS = {"controls": "Game on top, controls below",
           "off": "Game on top, bottom screen off",
           "both": "Both screens"}

# key: name, ROMs folder, extensions, emulators in order of preference, layouts
PLATFORMS = {
    "nds": ("Nintendo DS", "NDS", (".nds", ".zip"),
            ("dsperate", "drastic", "ra:melondsds", "ra:desmume"), DUAL),
    "n64": ("Nintendo 64", "N64", (".z64", ".n64", ".v64", ".zip"), ("mupen64plus",), ONE_SCREEN),
    "gba": ("Game Boy Advance", "GBA", (".gba", ".zip"), ("ra:mgba",), ONE_SCREEN),
    "gbc": ("Game Boy Color", "GBC", (".gbc", ".zip"), ("ra:gambatte",), ONE_SCREEN),
    "gb": ("Game Boy", "GB", (".gb", ".zip"), ("ra:gambatte",), ONE_SCREEN),
    "snes": ("Super Nintendo", "SNES", (".sfc", ".smc", ".zip"), ("ra:snes9x",), ONE_SCREEN),
    "nes": ("Nintendo", "NES", (".nes", ".zip"), ("ra:nestopia",), ONE_SCREEN),
    "genesis": ("Genesis", "Genesis", (".md", ".gen", ".bin", ".zip"),
                ("ra:genesis_plus_gx",), ONE_SCREEN),
}
NAMES = {"dsperate": "DSperate", "drastic": "DraStic", "mupen64plus": "Mupen64Plus", "ra:melondsds": "melonDS (RetroArch)",
         "ra:desmume": "DeSmuME (RetroArch)", "ra:mgba": "mGBA (RetroArch)",
         "ra:gambatte": "Gambatte (RetroArch)", "ra:snes9x": "Snes9x (RetroArch)",
         "ra:nestopia": "Nestopia (RetroArch)", "ra:genesis_plus_gx": "Genesis Plus GX (RetroArch)"}


def load_json(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w") as f:
        json.dump(data, f, indent=1)
    os.replace(path + ".new", path)


def find_core(name):
    for directory in CORE_DIRS:
        path = os.path.join(directory, f"{name}_libretro.so")
        if os.path.isfile(path):
            return path
    return None


def installed(emulator):
    if emulator == "mupen64plus":
        return os.access(M64P + "/bin/mupen64plus", os.X_OK)
    if emulator == "dsperate":
        return os.access(DSPERATE, os.X_OK)
    if emulator == "drastic":
        return any(os.access(path, os.X_OK) for path in DRASTIC)
    return bool(find_core(emulator[3:]) and shutil.which("retroarch"))


SHORT = {"nds": "DS", "n64": "N64", "gba": "GBA", "gbc": "GBC", "gb": "GB",
         "snes": "SNES", "nes": "NES", "genesis": "Genesis"}


def title_of(name):
    """A file's name as a title: no dump tags, and "X, The - Y" the right way round."""
    title = re.sub(r"\s*(\([^)]*\)|\[[^\]]*\])", "", name).strip()
    return re.sub(r"^(.*?), (The|A|An)\b", r"\2 \1", title) or name


class Game:
    def __init__(self, path, platform):
        self.path, self.platform = path, platform
        self.name = os.path.splitext(os.path.basename(path))[0]
        self.title = title_of(self.name)


def scan():
    games = []
    for key, (_, folder, extensions, _, _) in PLATFORMS.items():
        directory = os.path.join(ROMS, folder)
        try:
            os.makedirs(directory, exist_ok=True)
            names = os.listdir(directory)
        except OSError:
            continue
        games += [Game(os.path.join(directory, n), key) for n in names
                  if os.path.splitext(n)[1].lower() in extensions and not n.startswith(".")]
    return sorted(games, key=lambda g: g.title.lower())


def unpack(game):
    """Unpack a zipped game for an emulator that cannot read one. Returns the copy's path."""
    extensions = [e for e in PLATFORMS[game.platform][2] if e != ".zip"]
    with zipfile.ZipFile(game.path) as archive:
        roms = [i for i in archive.infolist() if not i.is_dir()
                and not os.path.basename(i.filename).startswith(".")
                and os.path.splitext(i.filename)[1].lower() in extensions]
        if not roms:
            raise ValueError(f"no {PLATFORMS[game.platform][0]} game inside it")
        rom = max(roms, key=lambda i: i.file_size)
        if rom.file_size > 128 << 20:               # the largest N64 cartridge is 64 MB
            raise ValueError("the game inside it is too large")
        os.makedirs(CACHE, exist_ok=True)
        path = os.path.join(CACHE, "unpacked-rom")
        with archive.open(rom) as source, open(path, "wb") as copy:
            shutil.copyfileobj(source, copy, 1 << 20)
    return path


def remove_unpacked():
    try:
        os.remove(os.path.join(CACHE, "unpacked-rom"))
    except OSError:
        pass


class Settings:
    def __init__(self):
        self.data = load_json(CONFIG)
        self.data.setdefault("platforms", {})
        self.data.setdefault("games", {})

    def emulator(self, game):
        """The emulator that will run this game, or None if there is none."""
        choices = PLATFORMS[game.platform][3]
        for wanted in (self.data["games"].get(game.path, {}).get("emulator"),
                       self.data["platforms"].get(game.platform), *choices):
            if wanted in choices and installed(wanted):
                return wanted
        return None

    def layout(self, game):
        layouts = PLATFORMS[game.platform][4]
        wanted = self.data["games"].get(game.path, {}).get("layout")
        return wanted if wanted in layouts else layouts[0]

    def set_game(self, game, emulator, layout):
        self.data["games"][game.path] = {"emulator": emulator, "layout": layout}
        save_json(CONFIG, self.data)

    def set_platform(self, platform, emulator):
        self.data["platforms"][platform] = emulator
        save_json(CONFIG, self.data)


class Running:
    """A started emulator, and the ways to ask it to do things."""

    def __init__(self, emulator, rom, layout):
        self.emulator = emulator
        os.makedirs(CACHE, exist_ok=True)
        self.log = os.path.join(CACHE, "last-game.log")
        env = dict(os.environ, PAN_MESA_DEBUG="noafbc")
        # pygame puts Crate's own window class in the environment; a game that
        # inherited it could not be told apart from Crate
        for name in ("SDL_VIDEO_WINDOW_POS", "SDL_X11_FORCE_OVERRIDE_REDIRECT",
                     "SDL_VIDEO_X11_WMCLASS", "SDL_VIDEO_WAYLAND_WMCLASS"):
            env.pop(name, None)
        wrapper, cwd = ["/usr/local/bin/rgds-xbox-run"], None
        if emulator == "mupen64plus":
            config = os.path.join(HOME, ".config/mupen64plus")
            shots = os.path.join(HOME, "Pictures")
            os.makedirs(config, exist_ok=True)
            os.makedirs(shots, exist_ok=True)       # it will not make this itself
            plugins = M64P + "/lib/mupen64plus"
            # Glide64mk2, not GLideN64: on this GPU's driver GLideN64 crashes (in
            # glBlitFramebuffer) half a minute into Ocarina of Time
            video = "mupen64plus-video-glide64mk2"
            if not os.path.isfile(f"{plugins}/{video}.so"):
                video = "mupen64plus-video-rice"
            command = [M64P + "/bin/mupen64plus", "--corelib", M64P + "/lib/libmupen64plus.so.2",
                       "--plugindir", plugins, "--datadir", M64P + "/share/mupen64plus",
                       "--configdir", config, "--sshotdir", shots,
                       "--gfx", video, "--windowed", "--resolution", "640x480",
                       # Glide64mk2's off-screen effects come out flipped on this GPU
                       "--set", "Video-Glide64mk2[fb_hires]=0", rom]
            # A window the size of the top screen, placed there without a frame.
            # It has no keyboard focus: the pad is read regardless, and the
            # controls below talk to it over stdin.
            env.update(RGDS_CONTROL="1", SDL_VIDEODRIVER="x11", SDL_VIDEO_WINDOW_POS="0,0",
                       SDL_X11_FORCE_OVERRIDE_REDIRECT="1",
                       SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS="1")
        elif emulator == "dsperate":
            if not os.path.isfile(DSPERATE_INI):
                os.makedirs(os.path.dirname(DSPERATE_INI), exist_ok=True)
                with open(DSPERATE_INI, "w") as f:
                    f.write(DSPERATE_DEFAULTS)
            command = [DSPERATE, rom, "--config", DSPERATE_INI, "--dual-window"]
            # One unframed window per screen, sized below.  SDL numbers the
            # bottom (primary) screen first, and drops the pad of an unfocused
            # window unless told not to.
            env.update(SDL_VIDEODRIVER="x11", SDL_X11_FORCE_OVERRIDE_REDIRECT="1",
                       SDL_VIDEO_X11_WMCLASS="dsperate",        # what is searched for below
                       DS_DUAL_SCREENS="upper=1,lower=0",
                       SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS="1")
            # Its own warning: "ondemand" mistakes an emulator's short bursts for idling
            if hw.read(hw.CPUFREQ + "/scaling_governor") == "ondemand":
                hw.write(hw.CPUFREQ + "/scaling_governor", "schedutil")     # put back by play()
        elif emulator == "drastic":
            binary = next(p for p in DRASTIC if os.access(p, os.X_OK))
            command, cwd = [binary, rom], os.path.dirname(binary)
            env.update(SDL_VIDEODRIVER="x11", SDL_VIDEO_WINDOW_POS="0,0",
                       SDL_X11_FORCE_OVERRIDE_REDIRECT="1")      # as above; untried
        else:
            command = ["retroarch", "-L", find_core(emulator[3:]),
                       "--appendconfig", self.retroarch_config(layout), rom]
            # As a native Wayland window it would get XP's frame and stay where
            # the shell puts it; as an X11 one it can be taken over, below.
            env["WAYLAND_DISPLAY"] = "none"
        with open(self.log, "w") as log:
            self.process = subprocess.Popen(wrapper + command, stdin=subprocess.PIPE, env=env,
                                            cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                            start_new_session=True)
        if emulator == "dsperate":
            self.fill_both_screens()
        if emulator.startswith("ra:"):
            self.take_over_window("^retroarch$", 640, 960 if layout == "both" else 480)

    @staticmethod
    def retroarch_config(layout):
        """Settings for this run only: a plain window, listening for commands."""
        path = os.path.join(CACHE, "retroarch.cfg")
        settings = {"video_fullscreen": "false", "video_window_show_decorations": "false",
                    "video_window_save_positions": "false", "pause_nonactive": "false",
                    "network_cmd_enable": "true", "network_cmd_port": "55355",
                    "quit_press_twice": "false", "config_save_on_exit": "false"}
        if layout == "both":
            settings["input_driver"] = "x"          # touches on the DS's lower screen
        with open(path, "w") as f:
            f.writelines(f'{key} = "{value}"\n' for key, value in settings.items())
        return path

    def take_over_window(self, classname, width, height):
        """Put a program's X11 window at the top left, out of the shell's hands.

        The shell frames and places every ordinary window; one marked
        override-redirect it leaves alone.
        """
        def xdotool(*args):
            try:
                return subprocess.run(["xdotool", *args], capture_output=True, text=True,
                                      timeout=5).stdout.split()
            except (OSError, subprocess.TimeoutExpired):
                return []

        deadline = time.monotonic() + 15
        found = []
        while not found and time.monotonic() < deadline and self.process.poll() is None:
            time.sleep(0.25)
            found = xdotool("search", "--classname", classname)
        if not found:
            return
        time.sleep(0.5)                             # let the shell finish framing it
        window = found[-1]
        xdotool("windowunmap", "--sync", window)
        time.sleep(0.3)
        xdotool("set_window", "--overrideredirect", "1", window)
        xdotool("windowmove", window, "0", "0")
        xdotool("windowsize", window, str(width), str(height))
        xdotool("windowmap", "--sync", window)
        xdotool("windowraise", window)

    def fill_both_screens(self):
        """Stretch DSperate's two windows over their screens (nothing else will)."""
        def xdotool(*args):
            try:
                return subprocess.run(["xdotool", *args], capture_output=True, text=True,
                                      timeout=5).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                return ""

        deadline, held_since = time.monotonic() + 20, None
        while time.monotonic() < deadline and self.process.poll() is None:
            time.sleep(0.4)
            windows = xdotool("search", "--classname", "^dsperate$").split()
            good = len(windows) >= 2
            for window in windows:
                y = 480 if "Bottom" in xdotool("getwindowname", window) else 0
                shape = xdotool("getwindowgeometry", "--shell", window).split()
                if not {"X=0", f"Y={y}", "WIDTH=640", "HEIGHT=480"} <= set(shape):
                    good = False
                    xdotool("windowmove", window, "0", str(y))
                    xdotool("windowsize", window, "640", "480")
                    xdotool("windowraise", window)
            # it sizes its windows again while starting: wait for ours to stick
            held_since = (held_since or time.monotonic()) if good else None
            if held_since and time.monotonic() - held_since > 3:
                return

    @property
    def controllable(self):
        return self.emulator not in ("drastic", "dsperate")

    def send(self, command):
        """save, load, screenshot or quit"""
        if self.emulator == "mupen64plus":
            try:
                self.process.stdin.write(f"{command}\n".encode())
                self.process.stdin.flush()
            except OSError:
                pass
        elif self.emulator == "dsperate":
            if command == "quit":
                self.signal_game(15)            # it writes its saves and leaves
        elif self.controllable:
            word = {"save": "SAVE_STATE", "load": "LOAD_STATE",
                    "screenshot": "SCREENSHOT", "quit": "QUIT"}[command]
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.sendto(word.encode(), ("127.0.0.1", 55355))

    def stop(self):
        """Make sure it has ended, the emulator behind the wrapper included."""
        for signal_number in (15, 9):
            if not self.signal_game(signal_number):
                return
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                time.sleep(0.1)
                if not self.signal_game(0):
                    return

    def signal_game(self, number):
        """Signal everything the start began (0: only ask); False if nothing is left."""
        self.process.poll()                     # reap the wrapper once it has gone
        try:
            os.killpg(self.process.pid, number)
            return True
        except OSError:
            return False


class Panel:
    """The bottom screen while a game runs on the top one."""

    def __init__(self, running, game):
        self.running, self.game = running, game
        os.environ["SDL_VIDEO_WINDOW_POS"] = "0,480"
        os.environ["SDL_X11_FORCE_OVERRIDE_REDIRECT"] = "1"     # covers the taskbar too
        pygame.display.init()
        pygame.display.set_caption("Crate controls")
        self.ui = hw.Canvas(pygame.display.set_mode((640, 480), pygame.NOFRAME))
        self.readout = hw.Readout()
        self.message, self.quit_armed, self.quit_asked = "", 0, 0
        self.dark = False

    def run(self):
        dirty = True
        while self.running.process.poll() is None:
            dirty = self.readout.update() or dirty
            if self.quit_armed and time.monotonic() - self.quit_armed > 3:
                self.quit_armed, dirty = 0, True
            if self.quit_asked and time.monotonic() - self.quit_asked > 6:
                self.running.stop()             # it did not listen
            if dirty and not self.dark:
                self.draw()
                pygame.display.flip()
                dirty = False
            for event in [pygame.event.wait(100)] + pygame.event.get():
                if self.dark:
                    if event.type == pygame.MOUSEBUTTONDOWN:
                        self.dark, dirty = False, True
                        hw.screen_power("bottom", True)
                    continue
                wanted = self.ui.event(event)
                if wanted:
                    self.act(*wanted)
                    dirty = True

    def draw(self):
        ui, r = self.ui, self.readout
        ui.start()
        for y in range(30):
            pygame.draw.line(ui.surface, (30 + y, 90 + y * 3, 210), (0, y), (639, y))
        platform = PLATFORMS[self.game.platform][0]
        ui.text(10, 15, f"{self.game.title}  -  {platform}  -  {NAMES[self.running.emulator]}",
                hw.WHITE, 13, True, width=620)
        for index, (label, action) in enumerate((("Save state", "save"), ("Load state", "load"),
                                                 ("Screenshot", "screenshot"), ("Quit game", "quit"))):
            if action == "quit" and self.quit_armed:
                label = "Tap to confirm"
            ui.button((10 + index * 156, 40, 148, 52), label, "send", action,
                      hw.ORANGE if action == "quit" else hw.PANEL, size=14)
        ui.graph((10, 104, 308, 100), "CPU", f"{r.sensors.cpu_ghz():.2f} GHz  {r.load:.0%}", r.cpu)
        ui.graph((322, 104, 308, 100), "GPU speed", f"{r.sensors.gpu_mhz()} MHz", r.gpu)
        cards = (("CPU temp", f"{r.temps.get('cpu', 0)} °C"), ("GPU temp", f"{r.temps.get('gpu', 0)} °C"),
                 ("RAM free", f"{r.available / 1024:.1f} GB"), ("Battery", f"{r.battery}%"))
        for index, (label, value) in enumerate(cards):
            x = 10 + index * 156
            pygame.draw.rect(ui.surface, hw.PANEL, (x, 214, 148, 50), border_radius=4)
            pygame.draw.rect(ui.surface, hw.EDGE, (x, 214, 148, 50), 1, border_radius=4)
            ui.text(x + 74, 227, label, hw.MUTED, 11, anchor="center")
            ui.text(x + 74, 248, value, hw.INK, 15, True, "center")
        ui.slider(20, 292, 600, "Top screen", hw.brightness("top"), "top")
        ui.slider(20, 334, 600, "Bottom screen", hw.brightness("bottom"), "bottom")
        ui.slider(20, 376, 600, "Volume", r.volume, "volume")
        current = hw.cpu_mode()
        for index, (mode, label) in enumerate(hw.MODES):
            ui.button((10 + index * 156, 404, 148, 38), label, "cpu", mode,
                      hw.ORANGE if mode == current else hw.PANEL)
        ui.button((478, 404, 152, 38), "Screen off", "dark")
        ui.text(320, 462, self.message or "Screen off: tap this screen to bring the controls back",
                hw.MUTED, 11, anchor="center")

    def act(self, action, value):
        if action == "send":
            if value == "quit":
                if not self.quit_armed:
                    self.quit_armed = time.monotonic()
                    return
                self.quit_armed, self.quit_asked = 0, time.monotonic()
            self.running.send(value)
            self.message = {"save": "State saved.", "load": "State loaded.",
                            "screenshot": "Screenshot taken.", "quit": "Closing the game..."}[value]
        elif action == "cpu":
            if not hw.set_cpu_mode(value):
                self.message = "Not allowed to change the CPU speed."
        elif action in ("top", "bottom"):
            hw.set_brightness(action, value)
        elif action == "volume":
            self.readout.volume = value
            hw.set_volume(value)
        elif action == "dark":
            self.dark = hw.screen_power("bottom", False)


def play(game, settings):
    """Run a game to its end. Returns a message if something went wrong."""
    emulator = settings.emulator(game)
    if not emulator:
        return f"No emulator installed for {PLATFORMS[game.platform][0]}."
    layout = settings.layout(game)
    rom = game.path
    # The others open a zip themselves. Mupen64Plus names its saves after the
    # cartridge, not the file, so they survive the copy being deleted.
    if emulator == "mupen64plus" and rom.lower().endswith(".zip"):
        try:
            rom = unpack(game)
        except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error) as error:
            remove_unpacked()
            return f"Could not unzip {os.path.basename(game.path)}: {error}"
    # exactly as the Tuner or the Console left them, whatever the game changes
    speed = [(path, hw.read(path)) for path in (hw.CPUFREQ + "/scaling_max_freq",
                                                hw.CPUFREQ + "/scaling_governor")]
    started = time.monotonic()
    pygame.display.quit()
    try:
        running = Running(emulator, rom, layout)
    except (OSError, StopIteration) as error:
        remove_unpacked()
        return f"{NAMES[emulator]} could not start: {error}"
    try:
        if layout == "controls":
            Panel(running, game).run()
        else:
            if layout == "off":
                hw.screen_power("bottom", False)    # back on when the game ends
            running.process.wait()
    finally:
        running.stop()
        remove_unpacked()
        hw.screen_power("bottom", True)
        for path, value in speed:
            hw.write(path, value)
        pygame.display.quit()
        played = load_json(PLAYED)
        entry = played.setdefault(game.path, {"seconds": 0})
        entry["seconds"] += int(time.monotonic() - started)
        entry["last"] = int(time.time())
        save_json(PLAYED, played)
    status = running.process.returncode
    return f"{NAMES[emulator]} ended with code {status}. See ~/.cache/crate/last-game.log" if status else ""


def duration(seconds):
    if not seconds:
        return "-"
    return f"{seconds // 3600} h" if seconds >= 3600 else f"{max(1, seconds // 60)} min"


class Library:
    ROWS, ROW_H = 11, 28

    def __init__(self, settings):
        self.settings = settings
        self.tab, self.selected, self.first = 0, 0, 0
        self.dialog = None          # (emulator, layout) while Properties is open
        self.message = ""
        self.ui = None
        self.rescan()

    def rescan(self):
        self.games = scan()
        self.played = load_json(PLAYED)
        self.selected = min(self.selected, max(0, len(self.games) - 1))

    @property
    def game(self):
        return self.games[self.selected] if self.games else None

    def select(self, index):
        self.selected = max(0, min(len(self.games) - 1, index))
        self.first = max(min(self.first, self.selected), self.selected - self.ROWS + 1, 0)

    def draw(self):
        ui = self.ui
        ui.start()
        ui.tabs(8, ("My Games", "Platforms"), self.tab)
        (self.draw_games, self.draw_platforms)[self.tab]()
        count = len(self.games)
        ui.text(12, 404, self.message or f"{count} game{'' if count == 1 else 's'}  -  ~/ROMs",
                hw.MUTED, 11, width=610)
        if self.dialog and self.game:
            self.draw_properties()

    def cover(self, game, box):
        box = pygame.Rect(box)
        art = os.path.join(os.path.dirname(game.path), "media", game.name + ".png")
        if os.path.isfile(art):
            try:
                image = pygame.image.load(art)
                scale = min(box.w / image.get_width(), box.h / image.get_height())
                image = pygame.transform.smoothscale(
                    image, (int(image.get_width() * scale), int(image.get_height() * scale)))
                self.ui.surface.blit(image, image.get_rect(center=box.center))
                return
            except pygame.error:
                pass
        hue = zlib.crc32(game.title.encode()) % 360 / 360
        colour = [int(v * 255) for v in colorsys.hsv_to_rgb(hue, 0.6, 0.6)]
        pygame.draw.rect(self.ui.surface, colour, box)
        for stripe in range(1, 6):
            pygame.draw.line(self.ui.surface, [min(255, c + 36) for c in colour],
                             (box.x, box.y + stripe * box.h // 9),
                             (box.right - 1, box.y + stripe * box.h // 14), 3)
        pygame.draw.rect(self.ui.surface, hw.PANEL, (box.x, box.bottom - 32, box.w, 22))
        self.ui.text(box.centerx, box.bottom - 21, game.title, size=12, bold=True,
                     anchor="center", width=box.w - 8)
        pygame.draw.rect(self.ui.surface, hw.EDGE, box, 1)

    def draw_games(self):
        ui = self.ui
        pygame.draw.rect(ui.surface, hw.PANEL, (8, 44, 436, 346))
        for x, name in ((16, "Title"), (300, "System"), (356, "Played")):
            ui.text(x, 58, name, hw.BLUE, 12, True)
        pygame.draw.line(ui.surface, hw.EDGE, (8, 72), (443, 72))
        if not self.games:
            for row, line in enumerate(("No games yet.", "",
                                        "Put them in a folder under ~/ROMs:",
                                        "NDS, N64, GBA, GBC, GB, SNES, NES, Genesis",
                                        "then tap Rescan.")):
                ui.text(226, 150 + row * 24, line, hw.MUTED, 13, anchor="center")
        for row, index in enumerate(range(self.first, min(len(self.games), self.first + self.ROWS))):
            game, y = self.games[index], 74 + row * self.ROW_H
            chosen = index == self.selected
            if chosen:
                pygame.draw.rect(ui.surface, hw.SELECT, (9, y, 400, self.ROW_H))
            ink = hw.WHITE if chosen else hw.INK
            ui.text(16, y + 14, game.title, ink, width=278)
            ui.text(300, y + 14, SHORT[game.platform], ink, 11, width=52)
            ui.text(356, y + 14, duration(self.played.get(game.path, {}).get("seconds")), ink, 11)
            ui.hit((9, y, 400, self.ROW_H), "game", index)
        ui.button((412, 76, 29, 150), "▲", "page", -1)
        ui.button((412, 232, 29, 150), "▼", "page", 1)
        pygame.draw.rect(ui.surface, hw.EDGE, (8, 44, 436, 346), 1)
        if self.game:
            self.cover(self.game, (468, 44, 140, 168))
            ui.text(538, 228, self.game.title, size=13, bold=True, anchor="center", width=172)
            emulator = self.settings.emulator(self.game)
            ui.text(538, 248, NAMES.get(emulator, "No emulator installed"), hw.MUTED, 11,
                    anchor="center", width=176)
            ui.button((452, 264, 172, 46), "PLAY", "play", fill=hw.ORANGE, size=18)
            ui.button((452, 318, 172, 32), "Properties...", "menu", self.selected)
        ui.button((452, 356, 172, 32), "Rescan", "rescan")

    def draw_platforms(self):
        ui = self.ui
        for x, name in ((16, "Platform"), (210, "Emulator"), (484, "State")):
            ui.text(x, 54, name, hw.BLUE, 12, True)
        for row, (key, (name, _, _, emulators, _)) in enumerate(PLATFORMS.items()):
            y = 68 + row * 40
            pygame.draw.rect(ui.surface, hw.PANEL, (8, y, 616, 38))
            ui.text(16, y + 19, name, size=13, bold=True)
            ready = [e for e in emulators if installed(e)]
            wanted = self.settings.data["platforms"].get(key)
            current = wanted if wanted in ready else (ready[0] if ready else emulators[0])
            ui.button((204, y + 4, 260, 30), NAMES[current], "platform", key)
            pygame.draw.rect(ui.surface, hw.GREEN if ready else hw.ORANGE, (484, y + 14, 10, 10))
            ui.text(500, y + 19, "Ready" if ready else "Not installed")

    def draw_properties(self):
        ui, game = self.ui, self.game
        emulator, layout = self.dialog
        shade = pygame.Surface(SIZE, pygame.SRCALPHA)
        shade.fill((0, 0, 0, 110))
        ui.surface.blit(shade, (0, 0))
        ui.hits = []                        # only the dialog takes taps now
        box = pygame.Rect(76, 48, 480, 320)
        pygame.draw.rect(ui.surface, hw.FACE, box)
        pygame.draw.rect(ui.surface, hw.BLUE, (box.x, box.y, box.w, 28))
        ui.text(box.x + 10, box.y + 14, f"{game.title} - Properties", hw.WHITE, 13, True, width=460)
        ui.text(box.x + 20, box.y + 50, "Play with:", hw.BLUE, 13, True)
        y = box.y + 78
        for choice in PLATFORMS[game.platform][3]:
            label = NAMES[choice] + ("" if installed(choice) else "  (not installed)")
            ui.radio(box.x + 28, y, label, choice == emulator, "emulator", choice)
            y += 30
        ui.text(box.x + 20, box.y + 178, "Screen layout:", hw.BLUE, 13, True)
        y = box.y + 206
        for choice in PLATFORMS[game.platform][4]:
            ui.radio(box.x + 28, y, LAYOUTS[choice], choice == layout, "layout", choice)
            y += 30
        ui.button((box.right - 196, box.bottom - 44, 86, 30), "OK", "ok")
        ui.button((box.right - 100, box.bottom - 44, 86, 30), "Cancel", "cancel")

    def act(self, action, value):
        """Returns "play" when the chosen game should start."""
        self.message = ""
        if action == "tab":
            self.tab, self.dialog = value, None
        elif action == "game":
            self.select(value)
        elif action == "page":
            self.select(self.selected + value * (self.ROWS - 1))
        elif action == "play":
            return "play"
        elif action == "rescan":
            self.rescan()
        elif action == "menu":
            self.select(value)
            self.dialog = (self.settings.emulator(self.game), self.settings.layout(self.game))
        elif action == "emulator" and installed(value):
            self.dialog = (value, self.dialog[1])
        elif action == "layout":
            self.dialog = (self.dialog[0], value)
        elif action == "ok":
            self.settings.set_game(self.game, *self.dialog)
            self.dialog = None
        elif action == "cancel":
            self.dialog = None
        elif action == "platform":
            ready = [e for e in PLATFORMS[value][3] if installed(e)]
            if ready:
                wanted = self.settings.data["platforms"].get(value)
                at = ready.index(wanted) if wanted in ready else 0
                self.settings.set_platform(value, ready[(at + 1) % len(ready)])
        return None

    def open_window(self):
        for name in ("SDL_VIDEO_WINDOW_POS", "SDL_X11_FORCE_OVERRIDE_REDIRECT"):
            os.environ.pop(name, None)
        pygame.display.init()
        hw.window_icon("sol.exe")                   # XP's Solitaire cards
        pygame.display.set_caption("Crate")
        surface = pygame.display.set_mode(SIZE)
        pygame.key.set_repeat(350, 110)
        self.ui = hw.Canvas(surface)

    def run(self):
        self.open_window()
        dirty = True
        keys = {pygame.K_UP: -1, pygame.K_DOWN: 1,
                pygame.K_PAGEUP: -self.ROWS, pygame.K_PAGEDOWN: self.ROWS}
        while True:
            if dirty:
                self.draw()
                pygame.display.flip()
                dirty = False
            wanted = None
            for event in [pygame.event.wait(500)] + pygame.event.get():
                if event.type == pygame.QUIT:
                    return 0
                if event.type == pygame.KEYDOWN:
                    dirty = True
                    if event.key == pygame.K_ESCAPE:
                        if not self.dialog:
                            return 0
                        self.dialog = None
                    elif event.key in keys and not self.dialog:
                        self.select(self.selected + keys[event.key])
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        if self.dialog:
                            self.act("ok", None)
                        elif self.game and self.tab == 0:
                            wanted = "play"
                    elif event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_TAB):
                        self.tab, self.dialog = 1 - self.tab, None
                elif event.type == pygame.MOUSEWHEEL:
                    self.select(self.selected - event.y)
                    dirty = True
                elif event.type == pygame.WINDOWEXPOSED:
                    dirty = True
                action = self.ui.event(event)
                if action:
                    wanted = self.act(*action) or wanted
                    dirty = True
            if wanted == "play" and self.game:
                self.message = play(self.game, self.settings)
                self.rescan()
                self.open_window()
                pygame.event.clear()
                dirty = True


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--play", metavar="FILE")
    parser.add_argument("--screenshot", metavar="FILE")
    parser.add_argument("--tab", type=int, default=0)
    args = parser.parse_args()
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy" if args.screenshot else "x11")
    pygame.font.init()
    library = Library(Settings())
    if args.screenshot:
        library.open_window()
        library.tab = args.tab
        library.draw()
        pygame.image.save(library.ui.surface, args.screenshot)
        return 0
    if args.play:
        path = os.path.abspath(args.play)
        game = next((g for g in library.games if g.path == path), None)
        if not game:
            print(f"{path} is not a game under ~/ROMs", file=sys.stderr)
            return 1
        message = play(game, library.settings)
        print(message)
        return 1 if message else 0
    return library.run()


if __name__ == "__main__":
    sys.exit(main())
