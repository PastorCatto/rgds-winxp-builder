#!/usr/bin/env python3
"""Windows Update for the RG DS: Debian and Armbian package updates in an XP window.

An ordinary X11 window (so the session frames it, on X11 and through Xwayland).
The updates are listed as XP's "Choose updates to install" lists them: by kind, each
with a check box. Everything that needs root is rgds-update-helper, run with pkexec.
"""
import ctypes
import fcntl
import importlib.util
import os
import select
import subprocess
import sys
import time
from PIL import Image, ImageDraw

HELPER = "/usr/local/sbin/rgds-update-helper"
WIDTH, HEIGHT = 600, 400
# The helper's kinds, as XP groups updates. Only the first is ticked to begin with.
KINDS = (("security", "High-priority updates"), ("software", "Software updates (optional)"),
         ("hardware", "Hardware updates (optional)"))
LIST = (12, 66, WIDTH - 12, 268)
ROW = 18
# XP Setup's five pulsing dots, from the user's own ISO as first boot extracted it.
DOTS = "/var/lib/rgds-setup/xp-assets/winntbbu"
DOT_SECONDS = 0.65    # one step, as the setup screens have it
VISIBLE = (LIST[3] - LIST[1] - 4) // ROW

spec = importlib.util.spec_from_file_location(
    "ui", os.path.join(os.path.dirname(os.path.realpath(__file__)), "../sbin/rgds-ui-common.py"))
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)

CLIENT_MESSAGE = 33


class XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int), ("data", ctypes.c_long * 5),
    ]


class XSizeHints(ctypes.Structure):
    _fields_ = [("flags", ctypes.c_long)] + [(n, ctypes.c_int) for n in (
        "x", "y", "width", "height", "min_width", "min_height", "max_width", "max_height",
        "width_inc", "height_inc", "min_aspect_x", "min_aspect_y", "max_aspect_x", "max_aspect_y",
        "base_width", "base_height", "win_gravity")]


class Window(ui.DualScreenWindow):
    """A fixed-size framed window; DualScreenWindow is the full-screen one of setup."""

    def __init__(self, title):
        x = self.x11 = ctypes.CDLL("libX11.so.6")
        for name, res, args in (
            ("XOpenDisplay", ctypes.c_void_p, [ctypes.c_char_p]),
            ("XDefaultScreen", ctypes.c_int, [ctypes.c_void_p]),
            ("XRootWindow", ctypes.c_ulong, [ctypes.c_void_p, ctypes.c_int]),
            ("XDefaultVisual", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_int]),
            ("XDefaultDepth", ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]),
            ("XConnectionNumber", ctypes.c_int, [ctypes.c_void_p]),
            ("XCreateSimpleWindow", ctypes.c_ulong, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                                     ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                                                     ctypes.c_ulong, ctypes.c_ulong]),
            ("XSelectInput", ctypes.c_int, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long]),
            ("XStoreName", ctypes.c_int, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]),
            ("XInternAtom", ctypes.c_ulong, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]),
            ("XSetWMProtocols", ctypes.c_int, [ctypes.c_void_p, ctypes.c_ulong,
                                               ctypes.POINTER(ctypes.c_ulong), ctypes.c_int]),
            ("XSetWMNormalHints", None, [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XSizeHints)]),
            ("XCreateGC", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]),
            ("XMapRaised", ctypes.c_int, [ctypes.c_void_p, ctypes.c_ulong]),
            ("XCreateImage", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int,
                                               ctypes.c_int, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                                               ctypes.c_int, ctypes.c_int]),
            ("XPutImage", ctypes.c_int, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p,
                                         ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                         ctypes.c_uint, ctypes.c_uint]),
            ("XFree", ctypes.c_int, [ctypes.c_void_p]),
            ("XPending", ctypes.c_int, [ctypes.c_void_p]),
            ("XNextEvent", ctypes.c_int, [ctypes.c_void_p, ctypes.POINTER(ui.XEvent)]),
            ("XFlush", ctypes.c_int, [ctypes.c_void_p]),
        ):
            f = getattr(x, name)
            f.restype, f.argtypes = res, args
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise RuntimeError("Cannot open X11 display")
        screen = x.XDefaultScreen(self.d)
        root = x.XRootWindow(self.d, screen)
        self.vis = x.XDefaultVisual(self.d, screen)
        self.depth = x.XDefaultDepth(self.d, screen)
        self.fd = x.XConnectionNumber(self.d)
        self.win = x.XCreateSimpleWindow(self.d, root, 60, 60, WIDTH, HEIGHT, 0, 0, 0xECE9D8)
        x.XSelectInput(self.d, self.win, ui.ExposureMask | ui.ButtonPressMask)
        x.XStoreName(self.d, self.win, title.encode())
        hints = XSizeHints(flags=(1 << 4) | (1 << 5), min_width=WIDTH, max_width=WIDTH,
                           min_height=HEIGHT, max_height=HEIGHT)
        x.XSetWMNormalHints(self.d, self.win, ctypes.byref(hints))
        self.delete = ctypes.c_ulong(x.XInternAtom(self.d, b"WM_DELETE_WINDOW", 0))
        x.XSetWMProtocols(self.d, self.win, ctypes.byref(self.delete), 1)
        self.gc = x.XCreateGC(self.d, self.win, 0, None)
        x.XMapRaised(self.d, self.win)
        x.XFlush(self.d)

    def blit(self, image):
        data = image.convert("RGBA").tobytes("raw", "BGRA")
        buffer = ctypes.create_string_buffer(data, len(data))
        ximage = self.x11.XCreateImage(self.d, self.vis, self.depth, ui.ZPixmap, 0,
                                       ctypes.c_void_p(ctypes.addressof(buffer)), WIDTH, HEIGHT, 32, WIDTH * 4)
        if ximage:
            self.x11.XPutImage(self.d, self.win, self.gc, ximage, 0, 0, 0, 0, WIDTH, HEIGHT)
            self.x11.XFree(ximage)
        self.x11.XFlush(self.d)

    def events(self):
        event = ui.XEvent()
        while self.x11.XPending(self.d) > 0:
            self.x11.XNextEvent(self.d, ctypes.byref(event))
            if event.type == ui.Expose:
                yield ("expose",)
            elif event.type == ui.ButtonPress and event.xbutton.button == 1:
                yield ("tap", event.xbutton.x, event.xbutton.y)
            elif event.type == ui.ButtonPress and event.xbutton.button in (4, 5):
                yield ("wheel", -1 if event.xbutton.button == 4 else 1)
            elif event.type == CLIENT_MESSAGE:
                message = ctypes.cast(ctypes.byref(event), ctypes.POINTER(XClientMessageEvent)).contents
                if message.data[0] == self.delete.value:
                    yield ("close",)


class Update:
    def __init__(self):
        assets = os.path.expanduser("~/win4wine/.local/assets")
        self.title = ui.load_xp_font(assets, "trebucbd.ttf", 20)
        self.bold = ui.load_xp_font(assets, "tahomabd.ttf", 12)
        self.text = ui.load_xp_font(assets, "tahoma.ttf", 12)
        self.process = None
        self.action = None
        self.partial = b""
        self.lines = []
        self.updates = {}     # name: {"version", "kind", "summary", "size"}
        self.chosen = set()
        self.current = None
        self.top = 0
        self.state = "idle"   # idle, checking, ready, current, installing, done, failed
        self.reboot = False
        self.dots = self.load_dots()

    @staticmethod
    def load_dots():
        try:
            return [Image.open(os.path.join(DOTS, f"bmp_{i}.png")).convert("RGB") for i in (185, 186, 187, 188)]
        except OSError:    # no setup files: plain dots of the same size and greens
            plain = []
            for colour in ((0, 128, 0), (30, 157, 30), (61, 185, 61), (92, 215, 92)):
                dot = Image.new("RGB", (9, 9), (0, 51, 153))
                ImageDraw.Draw(dot).ellipse((1, 1, 7, 7), fill=colour)
                plain.append(dot)
            return plain

    def busy(self):
        return self.state in ("checking", "installing")

    def phase(self):
        return int(time.monotonic() / DOT_SECONDS) % 4 if self.busy() else None

    def draw_dots(self, image):
        """On the blue bar while something runs, so that it is seen to."""
        phase = self.phase()
        for i in range(5):
            image.paste(self.dots[(i + phase) % 4], (WIDTH - 100 + i * 16, 24))

    # ---- the helper

    def start(self, action):
        command = ["pkexec", HELPER, action] + (sorted(self.chosen) if action == "install" else [])
        if action == "list":    # reads apt's lists as they are: no password
            command = [HELPER, action]
        self.action, self.lines, self.partial = action, [], b""
        self.state = "installing" if action == "install" else "checking"
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        flags = fcntl.fcntl(self.process.stdout, fcntl.F_GETFL)
        fcntl.fcntl(self.process.stdout, fcntl.F_SETFL, flags | os.O_NONBLOCK)

    def read(self):
        """Take what the helper has said; True when the window changed."""
        if not self.process:
            return False
        chunk = self.process.stdout.read()
        if chunk:
            *whole, self.partial = (self.partial + chunk).split(b"\n")
            self.lines += [l.decode("utf-8", "replace").rstrip() for l in whole if l.strip()]
            return True
        status = self.process.poll()
        if status is None:
            return False
        self.process = None
        if status:
            self.state = "failed"
        elif self.action in ("check", "list"):
            self.take([l.split()[1:] for l in self.lines if l.startswith("pkg ")])
            if self.action == "list" and not self.updates:
                self.state = "idle"    # the lists may be old: offer to check
        else:
            self.reboot = "reboot-required" in self.lines
            self.state = "done"
        return True

    def take(self, waiting):
        """The helper's NAME VERSION KIND lines, with apt's description and size."""
        self.updates = {name: {"version": version, "kind": kind, "summary": "", "size": 0}
                        for name, version, kind in waiting}
        if self.updates:
            shown = subprocess.run(["apt-cache", "show"] + [f"{n}={u['version']}" for n, u in self.updates.items()],
                                   capture_output=True, text=True, errors="replace").stdout
            for record in shown.split("\n\n"):
                fields = dict(l.split(": ", 1) for l in record.splitlines() if ": " in l and l[0] != " ")
                update = self.updates.get(fields.get("Package"))
                if update:
                    update["summary"] = fields.get("Description") or fields.get("Description-en", "")
                    update["size"] = int(fields.get("Size", 0))
        self.chosen = {n for n, u in self.updates.items() if u["kind"] == "security"}
        self.top, self.current = 0, None
        self.state = "ready" if self.updates else "current"

    def rows(self):
        """The list: a heading of each kind there is, then its updates."""
        rows = []
        for kind, heading in KINDS:
            names = sorted(n for n, u in self.updates.items() if u["kind"] == kind)
            if names:
                rows += [("heading", heading)] + [("update", n) for n in names]
        return rows

    def scroll(self, by):
        self.top = max(0, min(self.top + by, len(self.rows()) - VISIBLE))

    @staticmethod
    def size(count):
        return f"{count / 1048576:.1f} MB" if count >= 104858 else f"{max(1, count // 1024)} KB"

    def arrows(self):
        x = LIST[2] - 22
        return (x, LIST[1] + 1, LIST[2] - 1, LIST[1] + 22), (x, LIST[3] - 22, LIST[2] - 1, LIST[3] - 1)

    def draw_list(self, d):
        d.rectangle(LIST, fill=(255, 255, 255), outline=(127, 157, 185))
        rows = self.rows()
        for i, (what, value) in enumerate(rows[self.top:self.top + VISIBLE]):
            y = LIST[1] + 2 + i * ROW
            if what == "heading":
                d.rectangle((LIST[0] + 1, y, LIST[2] - 24, y + ROW - 1), fill=(214, 223, 247))
                d.text((20, y + 2), value, font=self.bold, fill=(0, 51, 153))
                continue
            if value == self.current:
                d.rectangle((LIST[0] + 1, y, LIST[2] - 24, y + ROW - 1), fill=(240, 244, 255))
            d.rectangle((24, y + 3, 35, y + 14), fill=(255, 255, 255), outline=(28, 81, 128))
            if value in self.chosen:
                d.line([(26, y + 8), (29, y + 11), (33, y + 5)], fill=(33, 161, 33), width=2)
            update = self.updates[value]
            label = f"{'Security update' if update['kind'] == 'security' else 'Update'} for {value} ({update['version']})"
            while label and d.textlength(label, font=self.text) > LIST[2] - 136:
                label = label[:-1]
            d.text((42, y + 2), label, font=self.text, fill=(0, 0, 0))
            size = self.size(update["size"])
            d.text((LIST[2] - 30 - d.textlength(size, font=self.text), y + 2), size, font=self.text, fill=(90, 90, 90))
        for rect, up in zip(self.arrows(), (True, False)):
            ui.draw_xp_button(d, rect, "", self.text)
            x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
            d.polygon([(x - 5, y + 2), (x + 5, y + 2), (x, y - 4)] if up else
                      [(x - 5, y - 2), (x + 5, y - 2), (x, y + 4)], fill=(77, 97, 133))

    def draw_details(self, d):
        y = LIST[3] + 8
        if self.current:
            ui.draw_wrapped(d, (18, y), self.updates[self.current]["summary"], self.text, WIDTH - 36,
                            fill=(0, 0, 0), line_h=16)
        total = sum(self.updates[n]["size"] for n in self.chosen)
        d.text((18, y + 36), f"{len(self.chosen)} of {len(self.updates)} selected, {self.size(total) if total else '0 KB'} to download",
               font=self.bold, fill=(0, 0, 0))
        if any(self.updates[n]["kind"] == "hardware" for n in self.chosen):
            ui.draw_wrapped(d, (18, y + 56), "Includes a kernel or firmware update. Connect the charger first.",
                            self.bold, WIDTH - 36, fill=(160, 0, 0), line_h=16)

    def tap(self, x, y):
        """A click in the list."""
        up, down = self.arrows()
        if ui.in_rect(x, y, up):
            self.scroll(-(VISIBLE - 2))
        elif ui.in_rect(x, y, down):
            self.scroll(VISIBLE - 2)
        elif ui.in_rect(x, y, LIST):
            rows = self.rows()
            index = self.top + (y - LIST[1] - 2) // ROW
            if 0 <= index < len(rows) and rows[index][0] == "update":
                self.current = rows[index][1]
                self.chosen ^= {self.current}

    # ---- the window

    def buttons(self):
        close = (WIDTH - 100, HEIGHT - 38, WIDTH - 16, HEIGHT - 14)
        main = (WIDTH - 260, HEIGHT - 38, WIDTH - 110, HEIGHT - 14)
        if self.state in ("checking", "installing"):
            return []
        label = {"ready": "Install updates", "failed": "Try again"}.get(self.state, "Check for updates")
        buttons = [(main, label), (close, "Close")]
        if self.state == "ready":
            buttons.append(((16, HEIGHT - 38, 116, HEIGHT - 14), "Select all"))
        return buttons

    def draw(self):
        image = Image.new("RGB", (WIDTH, HEIGHT), (236, 233, 216))
        d = ImageDraw.Draw(image)
        d.rectangle((0, 0, WIDTH, 56), fill=(0, 51, 153))
        d.rectangle((0, 56, WIDTH, 59), fill=(247, 148, 29))
        ready = self.state == "ready"
        ui.draw_shadow_text(d, (18, 16), "Choose updates to install" if ready else "Windows Update",
                            self.title, shadow=(0, 20, 70), offset=(1, 1))
        if self.busy():
            self.draw_dots(image)
        if ready:
            self.draw_list(d)
            self.draw_details(d)
        else:
            heading, body = {
                "idle": ("Keep your computer up to date",
                         "Check for updates to the Linux system underneath: security fixes and programs from Debian, "
                         "and Armbian's kernel and firmware."),
                "checking": ("Looking for updates...", "This needs a network connection and can take a minute."),
                "current": ("Your computer is up to date", "There is nothing to install."),
                "installing": ("Installing updates...", "Do not turn off your computer."),
                "done": ("Updates were installed",
                         "Restart your computer to finish." if self.reboot else "You can keep working."),
                "failed": ("The updates could not be installed" if self.action == "install"
                           else "Could not check for updates", "Check the network connection, then try again."),
            }[self.state]
            d.text((18, 74), heading, font=self.bold, fill=(0, 0, 0))
            ui.draw_wrapped(d, (18, 98), body, self.text, WIDTH - 36, fill=(0, 0, 0), line_h=17)
        if self.state in ("checking", "installing", "failed") and self.lines:
            d.rectangle((18, 192, WIDTH - 18, 340), fill=(255, 255, 255), outline=(127, 157, 185))
            for i, line in enumerate(self.lines[-9:]):
                while line and d.textlength(line, font=self.text) > WIDTH - 52:
                    line = line[:-1]
                d.text((26, 196 + i * 16), line, font=self.text, fill=(60, 60, 60))
        for rect, label in self.buttons():
            ui.draw_xp_button(d, rect, label, self.text, primary=label not in ("Close", "Select all"))
        return image

    def run(self):
        window = Window("Windows Update")
        self.start("list")    # what is already known to be waiting, at once
        dirty = True
        shown = None
        while True:
            if self.phase() != shown:
                shown, dirty = self.phase(), True
            if dirty:
                window.blit(self.draw())
                dirty = False
            watch = [window.fd] + ([self.process.stdout] if self.process else [])
            select.select(watch, [], [], 0.1 if self.busy() else 0.5)
            for event in window.events():
                if event[0] == "expose":
                    dirty = True
                elif event[0] == "close" and self.state != "installing":
                    return
                elif event[0] == "wheel" and self.state == "ready":
                    self.scroll(event[1] * 3)
                    dirty = True
                elif event[0] == "tap":
                    if self.state == "ready":
                        self.tap(event[1], event[2])
                        dirty = True
                    for rect, label in self.buttons():
                        if not ui.in_rect(event[1], event[2], rect):
                            continue
                        if label == "Close":
                            return
                        if label == "Select all":
                            self.chosen = set(self.updates)
                            continue
                        if label == "Install updates" and not self.chosen:
                            continue
                        again = self.state == "failed" and self.action == "install"
                        self.start("install" if self.state == "ready" or again else "check")
                        dirty = True
            dirty = self.read() or dirty


if __name__ == "__main__":
    sys.exit(Update().run())
