#!/usr/bin/env python3
"""
Shared lightweight X11 640x960 dual-screen Pillow framebuffer & widgets
for Anbernic RG DS Setup Stages 1, 2, and 3.

Zero GTK/Qt/SDL/browser bloat — talks straight to X11 via ctypes + XPutImage.
Top screen:    (0,   0) -> (640, 480)  [DSI-2]
Bottom screen: (0, 480) -> (640, 960)  [DSI-1]
"""
import ctypes
import ctypes.util
import gzip
import os
import select
import struct
import time
from PIL import Image, ImageDraw, ImageFont

CWOverrideRedirect = 1 << 9
CWBackPixel = 1 << 1
CWEventMask = 1 << 11
KeyPressMask = 1 << 0
ButtonPressMask = 1 << 2
ButtonReleaseMask = 1 << 3
PointerMotionMask = 1 << 6
ExposureMask = 1 << 15

KeyPress = 2
ButtonPress = 4
ButtonRelease = 5
MotionNotify = 6
Expose = 12
ZPixmap = 2


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("background_pixmap", ctypes.c_ulong),
        ("background_pixel", ctypes.c_ulong),
        ("border_pixmap", ctypes.c_ulong),
        ("border_pixel", ctypes.c_ulong),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("cursor", ctypes.c_ulong),
    ]


class XButtonEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong), ("time", ctypes.c_ulong),
        ("x", ctypes.c_int), ("y", ctypes.c_int), ("x_root", ctypes.c_int), ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint), ("button", ctypes.c_uint), ("same_screen", ctypes.c_int),
    ]


class XKeyEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong), ("time", ctypes.c_ulong),
        ("x", ctypes.c_int), ("y", ctypes.c_int), ("x_root", ctypes.c_int), ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint), ("keycode", ctypes.c_uint), ("same_screen", ctypes.c_int),
    ]


class XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xbutton", XButtonEvent),
        ("xkey", XKeyEvent),
        ("pad", ctypes.c_long * 24),
    ]


class DualScreenWindow:
    """Fullscreen 640x960 X11 window blitting Pillow RGB/RGBA images via XPutImage."""

    def __init__(self, title="RG DS Setup"):
        self.x11 = ctypes.CDLL(ctypes.util.find_library("X11"))
        x = self.x11
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XDefaultScreen.argtypes = [ctypes.c_void_p]
        x.XRootWindow.restype = ctypes.c_ulong
        x.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XDefaultVisual.restype = ctypes.c_void_p
        x.XDefaultVisual.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XDefaultDepth.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XConnectionNumber.argtypes = [ctypes.c_void_p]
        x.XCreateWindow.restype = ctypes.c_ulong
        x.XCreateWindow.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
            ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_int,
            ctypes.c_uint, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XSetWindowAttributes),
        ]
        x.XCreateGC.restype = ctypes.c_void_p
        x.XCreateGC.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
        x.XStoreName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]
        x.XMapRaised.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        x.XCreateImage.restype = ctypes.c_void_p
        x.XCreateImage.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
        ]
        x.XPutImage.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
        ]
        x.XFree.argtypes = [ctypes.c_void_p]
        x.XPending.argtypes = [ctypes.c_void_p]
        x.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(XEvent)]
        x.XLookupKeysym.restype = ctypes.c_ulong
        x.XLookupKeysym.argtypes = [ctypes.POINTER(XKeyEvent), ctypes.c_int]
        x.XKeysymToString.restype = ctypes.c_char_p
        x.XKeysymToString.argtypes = [ctypes.c_ulong]
        x.XFlush.argtypes = [ctypes.c_void_p]

        self.d = None
        for _ in range(40):
            self.d = x.XOpenDisplay(None)
            if self.d:
                break
            time.sleep(0.25)
        if not self.d:
            raise RuntimeError("Cannot open X11 display")

        self.scr = x.XDefaultScreen(self.d)
        self.root = x.XRootWindow(self.d, self.scr)
        self.vis = x.XDefaultVisual(self.d, self.scr)
        self.depth = x.XDefaultDepth(self.d, self.scr)
        self.fd = x.XConnectionNumber(self.d)

        attrs = XSetWindowAttributes()
        attrs.override_redirect = 1
        attrs.background_pixel = 0x000000
        attrs.event_mask = ExposureMask | ButtonPressMask | ButtonReleaseMask | KeyPressMask

        self.win = x.XCreateWindow(
            self.d, self.root, 0, 0, 640, 960, 0,
            self.depth, 1, self.vis,
            CWOverrideRedirect | CWBackPixel | CWEventMask, ctypes.byref(attrs),
        )
        x.XStoreName(self.d, self.win, title.encode("utf-8"))
        self.gc = x.XCreateGC(self.d, self.win, 0, None)
        x.XMapRaised(self.d, self.win)
        x.XSetInputFocus(self.d, self.win, 1, 0)
        x.XFlush(self.d)

    def blit_pair(self, top_img, bot_img):
        full = Image.new("RGB", (640, 960))
        full.paste(top_img.convert("RGB"), (0, 0))
        full.paste(bot_img.convert("RGB"), (0, 480))
        self.blit_full(full)

    def blit_full(self, img):
        # Convert RGB -> BGRA (BGRX) for standard 24/32-bit TrueColor X11
        bgra = img.convert("RGBA").tobytes("raw", "BGRA")
        buf = ctypes.create_string_buffer(bgra, len(bgra))
        ximg = self.x11.XCreateImage(
            self.d, self.vis, self.depth, ZPixmap, 0,
            # addressof, not cast: cast ties buf into a reference cycle, so each frame
            # stays in memory until the garbage collector runs.
            ctypes.c_void_p(ctypes.addressof(buf)), 640, 960, 32, 640 * 4,
        )
        if ximg:
            self.x11.XPutImage(self.d, self.win, self.gc, ximg, 0, 0, 0, 0, 640, 960)
            # Detach buffer pointer before freeing XImage struct so XDestroyImage won't free Python buffer
            self.x11.XFree(ximg)
        self.x11.XFlush(self.d)

    def poll_events(self, timeout=0.05):
        out = []
        if self.x11.XPending(self.d) == 0:
            select.select([self.fd], [], [], timeout)
        ev = XEvent()
        while self.x11.XPending(self.d) > 0:
            self.x11.XNextEvent(self.d, ctypes.byref(ev))
            if ev.type == Expose:
                out.append(("expose",))
            elif ev.type == ButtonPress and ev.xbutton.button == 1:
                out.append(("tap", ev.xbutton.x, ev.xbutton.y))
            elif ev.type == KeyPress:
                ks = self.x11.XLookupKeysym(ctypes.byref(ev.xkey), 0)
                name = self.x11.XKeysymToString(ks)
                out.append(("key", name.decode("ascii", "ignore") if name else ""))
        return out


# ---------------- Real 8x16 IBM VGA Bitmap Console (Stage 1) ----------------
VGA_BLUE = (0, 0, 170)
VGA_GRAY = (170, 170, 170)
VGA_WHITE = (255, 255, 255)
VGA_YELLOW = (255, 255, 85)
VGA_BLACK = (0, 0, 0)
VGA_CYAN = (85, 255, 255)
VGA_RED = (255, 85, 85)

_VGA_GLYPHS = None


def load_vga_glyphs():
    global _VGA_GLYPHS
    if _VGA_GLYPHS is not None:
        return _VGA_GLYPHS
    glyphs = {}
    for p in (
        "/usr/share/consolefonts/Uni2-VGA16.psf.gz",
        "/usr/share/consolefonts/Lat15-VGA16.psf.gz",
        "/usr/share/consolefonts/CyrSlav-VGA16.psf.gz",
        "/usr/share/consolefonts/Fixed16.psf.gz",
    ):
        if not os.path.exists(p):
            continue
        raw = gzip.open(p, "rb").read()
        magic = struct.unpack_from("<H", raw, 0)[0]
        if magic == 0x0436:
            bpg = raw[3]
            gdata = raw[4:]
        else:
            _, hdrsz, _, _, bpg, _, _ = struct.unpack_from("<IIIIIII", raw, 4)
            gdata = raw[hdrsz:]
        for ci in range(32, 127):
            glyphs[chr(ci)] = gdata[ci * bpg:(ci + 1) * bpg]
        break
    if not glyphs:
        # Minimal fallback if console-setup fonts aren't installed
        for ci in range(32, 127):
            glyphs[chr(ci)] = bytes([0] * 16)
    box = {
        "═": [0, 0, 0, 0, 0, 0, 0xFF, 0, 0xFF, 0, 0, 0, 0, 0, 0, 0],
        "║": [0x28] * 16,
        "╔": [0, 0, 0, 0, 0, 0, 0x3F, 0x20, 0x2F, 0x28, 0x28, 0x28, 0x28, 0x28, 0x28, 0x28],
        "╗": [0, 0, 0, 0, 0, 0, 0xF8, 0x08, 0xE8, 0x28, 0x28, 0x28, 0x28, 0x28, 0x28, 0x28],
        "╚": [0x28, 0x28, 0x28, 0x28, 0x28, 0x28, 0x2F, 0x20, 0x3F, 0, 0, 0, 0, 0, 0, 0],
        "╝": [0x28, 0x28, 0x28, 0x28, 0x28, 0x28, 0xE8, 0x08, 0xF8, 0, 0, 0, 0, 0, 0, 0],
        "─": [0, 0, 0, 0, 0, 0, 0, 0xFF, 0, 0, 0, 0, 0, 0, 0, 0],
        "│": [0x10] * 16,
        "┌": [0, 0, 0, 0, 0, 0, 0, 0x1F, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10],
        "┐": [0, 0, 0, 0, 0, 0, 0, 0xF0, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10],
        "└": [0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F, 0, 0, 0, 0, 0, 0, 0, 0],
        "┘": [0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0xF0, 0, 0, 0, 0, 0, 0, 0, 0],
        "█": [0xFF] * 16,
        "░": [0x88, 0x22, 0x44, 0x11] * 4,
        "►": [0, 0, 0x40, 0x60, 0x70, 0x78, 0x7C, 0x7E, 0x7C, 0x78, 0x70, 0x60, 0x40, 0, 0, 0],
        "•": [0, 0, 0, 0, 0, 0, 0x18, 0x3C, 0x3C, 0x18, 0, 0, 0, 0, 0, 0],
    }
    for k, v in box.items():
        glyphs[k] = bytes(v)
    _VGA_GLYPHS = glyphs
    return glyphs


class VGAConsole:
    def __init__(self, bg=VGA_BLUE):
        self.glyphs = load_vga_glyphs()
        self.img = Image.new("RGB", (640, 480), bg)
        self.px = self.img.load()

    def put_char(self, col, row, ch, fg=VGA_GRAY, bg=VGA_BLUE):
        if not (0 <= col < 80 and 0 <= row < 30):
            return
        bits = self.glyphs.get(ch, self.glyphs[" "])
        x0, y0 = col * 8, row * 16
        for dy in range(16):
            b = bits[dy]
            for dx in range(8):
                self.px[x0 + dx, y0 + dy] = fg if (b & (0x80 >> dx)) else bg

    def puts(self, col, row, text, fg=VGA_GRAY, bg=VGA_BLUE):
        for i, ch in enumerate(text):
            self.put_char(col + i, row, ch, fg, bg)

    def fill_row(self, row, bg=VGA_GRAY, fg=VGA_BLACK, c1=0, c2=80):
        for c in range(c1, c2):
            self.put_char(c, row, " ", fg, bg)

    def box(self, c1, r1, c2, r2, double=True, fg=VGA_GRAY, bg=VGA_BLUE):
        tl, tr, bl, br, h, v = ("╔", "╗", "╚", "╝", "═", "║") if double else ("┌", "┐", "└", "┘", "─", "│")
        self.put_char(c1, r1, tl, fg, bg)
        self.put_char(c2, r1, tr, fg, bg)
        self.put_char(c1, r2, bl, fg, bg)
        self.put_char(c2, r2, br, fg, bg)
        for c in range(c1 + 1, c2):
            self.put_char(c, r1, h, fg, bg)
            self.put_char(c, r2, h, fg, bg)
        for r in range(r1 + 1, r2):
            self.put_char(c1, r, v, fg, bg)
            self.put_char(c2, r, v, fg, bg)


# ---------------- Shared XP Font & Drawing Helpers (Stages 2 & 3) ----------------
def load_xp_font(assets_root, name, size):
    candidates = [
        os.path.join(assets_root, "fonts", name),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if "bd" in name or "framd" in name else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def draw_shadow_text(draw, pos, text, font, fill=(255, 255, 255), shadow=(0, 51, 153), offset=(2, 2)):
    x, y = pos
    draw.text((x + offset[0], y + offset[1]), text, font=font, fill=shadow)
    draw.text((x, y), text, font=font, fill=fill)


def draw_wrapped(draw, pos, text, font, max_w, fill=(255, 255, 255), line_h=18, shadow=None):
    x, y = pos
    for para in text.split("\n"):
        if not para:
            y += line_h // 2
            continue
        words = para.split()
        line = ""
        for w in words:
            test = (line + " " + w).strip()
            if draw.textlength(test, font=font) <= max_w:
                line = test
            else:
                if shadow:
                    draw.text((x + 1, y + 1), line, font=font, fill=shadow)
                draw.text((x, y), line, font=font, fill=fill)
                y += line_h
                line = w
        if line:
            if shadow:
                draw.text((x + 1, y + 1), line, font=font, fill=shadow)
            draw.text((x, y), line, font=font, fill=fill)
            y += line_h
    return y


def draw_xp_button(draw, rect, label, font, primary=False):
    x1, y1, x2, y2 = rect
    draw.rounded_rectangle(rect, radius=3, fill=(243, 242, 236), outline=(0, 60, 116), width=1)
    draw.line([(x1 + 2, y1 + 1), (x2 - 2, y1 + 1)], fill=(255, 255, 255))
    draw.line([(x1 + 2, y2 - 1), (x2 - 2, y2 - 1)], fill=(214, 208, 197))
    if primary:
        draw.rounded_rectangle((x1 + 1, y1 + 1, x2 - 1, y2 - 1), radius=2, outline=(105, 168, 240), width=1)
    tw = draw.textlength(label, font=font)
    draw.text((x1 + (x2 - x1 - tw) // 2, y1 + (y2 - y1 - 13) // 2), label, font=font, fill=(0, 0, 0))


def in_rect(x, y, rect):
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


class TouchKeyboard:
    """Integrated beige Windows XP QWERTY/Symbols touch keyboard for Stage 2 & Stage 3."""

    ALPHA_ROWS = [
        [("q", 1), ("w", 1), ("e", 1), ("r", 1), ("t", 1), ("y", 1), ("u", 1), ("i", 1), ("o", 1), ("p", 1), ("Bksp", 1.7)],
        [("a", 1), ("s", 1), ("d", 1), ("f", 1), ("g", 1), ("h", 1), ("j", 1), ("k", 1), ("l", 1), ("Enter", 1.9)],
        [("Shift", 1.6), ("z", 1), ("x", 1), ("c", 1), ("v", 1), ("b", 1), ("n", 1), ("m", 1), (".", 1), ("-", 1), ("_", 1)],
        [("123", 1.6), ("Space", 5.6), ("Clear", 1.6), ("Done", 1.8)],
    ]
    SYM_ROWS = [
        [("1", 1), ("2", 1), ("3", 1), ("4", 1), ("5", 1), ("6", 1), ("7", 1), ("8", 1), ("9", 1), ("0", 1), ("Bksp", 1.7)],
        [("!", 1), ("@", 1), ("#", 1), ("$", 1), ("%", 1), ("^", 1), ("&", 1), ("*", 1), ("(", 1), (")", 1), ("Enter", 1.7)],
        [("Shift", 1.5), ("-", 1), ("_", 1), ("=", 1), ("+", 1), ("/", 1), ("?", 1), (":", 1), (".", 1), (",", 1), ("'", 1)],
        [("ABC", 1.6), ("Space", 5.6), ("Clear", 1.6), ("Done", 1.8)],
    ]

    def __init__(self, y_top=206, y_bot=430, font_key=None, font_mod=None):
        self.y_top = y_top
        self.y_bot = y_bot
        self.shift = False
        self.sym = False
        self.held = set()  # keys drawn as held down
        self.font_key = font_key or ImageFont.load_default()
        self.font_mod = font_mod or self.font_key
        self._rects = []

    def rows(self):
        return self.SYM_ROWS if self.sym else self.ALPHA_ROWS

    def draw(self, draw):
        draw.rectangle((0, self.y_top, 640, self.y_bot), fill=(236, 233, 216))
        draw.line([(0, self.y_top), (640, self.y_top)], fill=(127, 157, 185), width=2)
        rows = self.rows()
        gap = 5
        mx = 8
        row_h = (self.y_bot - self.y_top - 12 - gap * (len(rows) - 1)) // len(rows)
        ky = self.y_top + 6
        self._rects = []
        for row in rows:
            tot = sum(u for _, u in row)
            usable = 640 - 2 * mx - gap * (len(row) - 1)
            cx = float(mx)
            for lbl, u in row:
                kw = usable * (u / tot)
                rect = (int(cx), ky, int(cx + kw), ky + row_h)
                disp = lbl.upper() if (self.shift and len(lbl) == 1 and lbl.isalpha()) else lbl
                is_mod = len(lbl) > 1 and lbl != "Space"
                active = (lbl == "Shift" and self.shift) or disp in self.held
                fill = (49, 106, 197) if active else ((223, 220, 208) if is_mod else (246, 245, 240))
                fg = (255, 255, 255) if active else (17, 17, 17)
                x1, y1, x2, y2 = rect
                draw.rectangle(rect, fill=fill, outline=(128, 128, 128))
                draw.line([(x1 + 1, y1 + 1), (x2 - 1, y1 + 1)], fill=(255, 255, 255))
                draw.line([(x1 + 1, y1 + 1), (x1 + 1, y2 - 1)], fill=(255, 255, 255))
                draw.line([(x1 + 1, y2 - 1), (x2 - 1, y2 - 1)], fill=(96, 96, 96))
                draw.line([(x2 - 1, y1 + 1), (x2 - 1, y2 - 1)], fill=(96, 96, 96))
                f = self.font_mod if is_mod else self.font_key
                tw = draw.textlength(disp, font=f)
                draw.text((x1 + (x2 - x1 - tw) // 2, y1 + (y2 - y1 - 15) // 2), disp, font=f, fill=fg)
                self._rects.append((rect, disp))
                cx += kw + gap
            ky += row_h + gap

    def handle_tap(self, x, y, text):
        """Returns (new_text, action) where action is None | 'enter' | 'done' | 'changed'."""
        for rect, lbl in self._rects:
            if in_rect(x, y, rect):
                if lbl == "Shift":
                    self.shift = not self.shift
                    return text, "changed"
                if lbl in ("123", "ABC"):
                    self.sym = not self.sym
                    self.shift = False
                    return text, "changed"
                if lbl == "Bksp":
                    return text[:-1], "changed"
                if lbl == "Clear":
                    return "", "changed"
                if lbl == "Space":
                    return text + " ", "changed"
                if lbl == "Enter":
                    return text, "enter"
                if lbl == "Done":
                    return text, "done"
                self.shift = False
                return text + lbl, "changed"
        return text, None
