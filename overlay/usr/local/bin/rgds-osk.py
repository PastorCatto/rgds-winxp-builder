#!/usr/bin/env python3
"""
RG DS Touch Keyboard: the setup wizard's XP keyboard, on the lower half of the
bottom screen (works in the LightDM greeter and in the Windows XP session).

- Keys are typed on a kernel virtual keyboard (uinput), so they reach whatever
  has the focus: Wine and other X11 windows, and native Wayland ones such as
  Chromium, which XTest cannot reach. XTest is the fallback.
- The window is override-redirect and of type "utility", so that tapping it
  leaves the keyboard focus where it is.
- --toggle (single instance show/hide), --greeter, --top (top screen), and
  --pad for the older full-screen keyboard with a trackpad strip.
"""
import ctypes
import ctypes.util
import os
import signal
import sys
import time

# X11 constants
CWOverrideRedirect = 1 << 9
CWBackPixel = 1 << 1
CWEventMask = 1 << 11
ExposureMask = 1 << 15
ButtonPressMask = 1 << 2
ButtonReleaseMask = 1 << 3
PointerMotionMask = 1 << 6
Button1MotionMask = 1 << 8

Expose = 12
ButtonPress = 4
ButtonRelease = 5
MotionNotify = 6

WIN_X, WIN_Y, WIN_W, WIN_H = 0, 480, 640, 480

# Colors (RGB 24-bit TrueColor — Classic Windows XP Luna palette)
COL_BG = 0xECE9D8          # Classic XP Luna beige-gray
COL_TITLE = 0x0A246A       # Classic XP titlebar blue
COL_TITLE_TXT = 0xFFFFFF
COL_PAD_BG = 0x223042      # Trackpad surface
COL_PAD_BORDER = 0x7F9DB9
COL_KEY = 0xF5F4EE
COL_KEY_ACTIVE = 0x316AC5  # XP selection blue
COL_KEY_MOD = 0xDFDCD0
COL_KEY_TXT = 0x111111
COL_KEY_TXT_ACT = 0xFFFFFF
COL_HILITE = 0xFFFFFF
COL_SHADOW = 0x808080
COL_DARK = 0x404040
COL_CLOSE = 0xC84632       # XP close button red

# Keyboard layout: list of rows, each item = (normal_label, shifted_label, x11_keysym_name, width_units, is_mod)
ROWS = [
    [
        ("`", "~", "grave", 1.0, False),
        ("1", "!", "1", 1.0, False),
        ("2", "@", "2", 1.0, False),
        ("3", "#", "3", 1.0, False),
        ("4", "$", "4", 1.0, False),
        ("5", "%", "5", 1.0, False),
        ("6", "^", "6", 1.0, False),
        ("7", "&", "7", 1.0, False),
        ("8", "*", "8", 1.0, False),
        ("9", "(", "9", 1.0, False),
        ("0", ")", "0", 1.0, False),
        ("-", "_", "minus", 1.0, False),
        ("=", "+", "equal", 1.0, False),
        ("Bksp", "Bksp", "BackSpace", 1.8, True),
    ],
    [
        ("Tab", "Tab", "Tab", 1.3, True),
        ("q", "Q", "q", 1.0, False),
        ("w", "W", "w", 1.0, False),
        ("e", "E", "e", 1.0, False),
        ("r", "R", "r", 1.0, False),
        ("t", "T", "t", 1.0, False),
        ("y", "Y", "y", 1.0, False),
        ("u", "U", "u", 1.0, False),
        ("i", "I", "i", 1.0, False),
        ("o", "O", "o", 1.0, False),
        ("p", "P", "p", 1.0, False),
        ("[", "{", "bracketleft", 1.0, False),
        ("]", "}", "bracketright", 1.0, False),
        ("\\", "|", "backslash", 1.5, False),
    ],
    [
        ("Caps", "CAPS", "Caps_Lock", 1.6, True),
        ("a", "A", "a", 1.0, False),
        ("s", "S", "s", 1.0, False),
        ("d", "D", "d", 1.0, False),
        ("f", "F", "f", 1.0, False),
        ("g", "G", "g", 1.0, False),
        ("h", "H", "h", 1.0, False),
        ("j", "J", "j", 1.0, False),
        ("k", "K", "k", 1.0, False),
        ("l", "L", "l", 1.0, False),
        (";", ":", "semicolon", 1.0, False),
        ("'", "\"", "apostrophe", 1.0, False),
        ("Enter", "Enter", "Return", 2.2, True),
    ],
    [
        ("Shift", "SHIFT", "Shift_L", 2.0, True),
        ("z", "Z", "z", 1.0, False),
        ("x", "X", "x", 1.0, False),
        ("c", "C", "c", 1.0, False),
        ("v", "V", "v", 1.0, False),
        ("b", "B", "b", 1.0, False),
        ("n", "N", "n", 1.0, False),
        ("m", "M", "m", 1.0, False),
        (",", "<", "comma", 1.0, False),
        (".", ">", "period", 1.0, False),
        ("/", "?", "slash", 1.0, False),
        ("Up", "Up", "Up", 1.1, True),
        ("Del", "Del", "Delete", 1.7, True),
    ],
    [
        ("Esc", "Esc", "Escape", 1.3, True),
        ("Ctrl", "CTRL", "Control_L", 1.4, True),
        ("Win", "Win", "Super_L", 1.3, True),
        ("Alt", "ALT", "Alt_L", 1.3, True),
        ("Space", "Space", "space", 5.2, False),
        ("Lt", "Lt", "Left", 1.4, True),
        ("Dn", "Dn", "Down", 1.4, True),
        ("Rt", "Rt", "Right", 1.4, True),
    ],
]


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
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("button", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
    ]


class XMotionEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("is_hint", ctypes.c_char),
        ("same_screen", ctypes.c_int),
    ]


class XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xbutton", XButtonEvent),
        ("xmotion", XMotionEvent),
        ("pad", ctypes.c_long * 24),
    ]


def load_libs():
    x11 = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
    xtst = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xtst") or "libXtst.so.6")

    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
    x11.XDefaultScreen.restype = ctypes.c_int
    x11.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XRootWindow.restype = ctypes.c_ulong
    x11.XDisplayWidth.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XDisplayWidth.restype = ctypes.c_int
    x11.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XDisplayHeight.restype = ctypes.c_int
    x11.XDefaultDepth.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XDefaultDepth.restype = ctypes.c_int
    x11.XDefaultVisual.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XDefaultVisual.restype = ctypes.c_void_p
    x11.XCreateWindow.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_int,
        ctypes.c_uint, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XSetWindowAttributes)
    ]
    x11.XCreateWindow.restype = ctypes.c_ulong
    x11.XMoveWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int]
    x11.XCreatePixmap.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
    x11.XCreatePixmap.restype = ctypes.c_ulong
    x11.XCreateGC.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
    x11.XCreateGC.restype = ctypes.c_void_p
    x11.XSetForeground.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    x11.XFillRectangle.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
    x11.XDrawLine.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    x11.XDrawString.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    x11.XLoadQueryFont.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    x11.XLoadQueryFont.restype = ctypes.c_void_p
    x11.XLoadFont.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    x11.XLoadFont.restype = ctypes.c_ulong
    x11.XSetFont.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    x11.XSetWindowBackgroundPixmap.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    x11.XClearWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XMapRaised.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XStoreName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]
    x11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(XEvent)]
    x11.XCreateImage.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
    ]
    x11.XCreateImage.restype = ctypes.c_void_p
    x11.XPutImage.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
    ]
    x11.XFree.argtypes = [ctypes.c_void_p]
    x11.XConnectionNumber.argtypes = [ctypes.c_void_p]
    x11.XConnectionNumber.restype = ctypes.c_int
    x11.XPending.argtypes = [ctypes.c_void_p]
    x11.XPending.restype = ctypes.c_int
    x11.XRestackWindows.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.c_int]
    x11.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
    x11.XStringToKeysym.restype = ctypes.c_ulong
    x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XKeysymToKeycode.restype = ctypes.c_ubyte

    xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    xtst.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
    xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    return x11, xtst


def pid_file_path():
    rt = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/rgds-osk-{os.getuid()}"
    os.makedirs(rt, exist_ok=True)
    return os.path.join(rt, "rgds-osk.pid")


def kill_existing():
    pf = pid_file_path()
    try:
        pid = int(open(pf).read().strip())
        if pid != os.getpid():
            os.kill(pid, signal.SIGTERM)
            try:
                os.unlink(pf)
            except OSError:
                pass
            return True
    except Exception:
        try:
            os.unlink(pf)
        except OSError:
            pass
    return False


def detect_theme(argv):
    for i, a in enumerate(argv[1:]):
        if a == "--theme" and i + 2 < len(argv):
            t = argv[i + 2].strip().lower()
            if t in ("win7", "xp"):
                return t
        elif a.startswith("--theme="):
            t = a.split("=", 1)[1].strip().lower()
            if t in ("win7", "xp"):
                return t
    # Auto-detect Windows 7 mode
    try:
        for p in ("/var/lib/rgds-setup/os", "/var/lib/rgds-bootmgr/target"):
            if os.path.exists(p) and "win7" in open(p).read().strip().lower():
                return "win7"
        import json
        for sp in (
            os.path.expanduser("~/.config/win4wine/session.json"),
            os.path.expanduser("~/win4wine/.local/state/session.json"),
            "/etc/lightdm/lightdm.conf.d/50-rgds-win7.conf",
        ):
            if os.path.exists(sp):
                txt = open(sp, errors="ignore").read().lower()
                if "win7" in txt:
                    return "win7"
    except Exception:
        pass
    return "xp"


def run_win7_aero_osk(x11, xtst, d, scr, root, scr_w, scr_h, greeter_mode, start_top):
    """Run the 2/3-height (640x320) Windows 7 Aero Glass On-Screen Keyboard (osk.exe)."""
    if "/usr/local/lib/rgds" not in sys.path:
        sys.path.insert(0, "/usr/local/lib/rgds")
    from win7_osk_render import AeroOSKRenderer

    win_w = scr_w if scr_w >= 320 else 640
    # 2/3 height of a 480px bottom display = 320px
    panel_h = (scr_h // 2) if scr_h >= 640 else scr_h
    win_h = max(240, int(round(panel_h * 2 / 3)))
    on_top = start_top and not greeter_mode
    win_x = 0
    win_y = 0 if on_top else (scr_h - win_h)

    attrs = XSetWindowAttributes()
    attrs.override_redirect = 1
    attrs.background_pixel = 0x164E8A
    attrs.event_mask = ExposureMask | ButtonPressMask | ButtonReleaseMask

    depth = x11.XDefaultDepth(d, scr)
    visual = x11.XDefaultVisual(d, scr)
    win = x11.XCreateWindow(
        d, root, win_x, win_y, win_w, win_h, 0,
        depth, 1, visual,
        CWOverrideRedirect | CWBackPixel | CWEventMask, ctypes.byref(attrs),
    )
    x11.XStoreName(d, win, b"rgds-osk")
    gc = x11.XCreateGC(d, win, 0, None)

    renderer = AeroOSKRenderer(width=win_w, height=win_h, greeter_mode=greeter_mode, oobe_mode=False)

    shift_on = False
    caps_on = False
    ctrl_on = False
    alt_on = False
    pressed_key = None

    def in_rect(px, py, rect):
        rx, ry, rw, rh = rect
        return rx <= px < rx + rw and ry <= py < ry + rh

    def blit(pil_rgba):
        rgb = pil_rgba.convert("RGB")
        # Convert RGB -> BGRA (little-endian X11 24/32bpp ZPixmap)
        r, g, b = rgb.split()
        from PIL import Image
        a = Image.new("L", rgb.size, 255)
        bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()
        buf = ctypes.create_string_buffer(bgra, len(bgra))
        ximg = x11.XCreateImage(d, visual, depth, 2, 0, ctypes.c_void_p(ctypes.addressof(buf)), win_w, win_h, 32, 0)
        if ximg:
            x11.XPutImage(d, win, gc, ximg, 0, 0, 0, 0, win_w, win_h)
            x11.XFree(ximg)
        x11.XFlush(d)

    def redraw():
        img = renderer.render(
            shift_on=shift_on, caps_on=caps_on,
            ctrl_on=ctrl_on, alt_on=alt_on,
            pressed_key=pressed_key,
        )
        blit(img)

    def keycode(ksym_name):
        ks = x11.XStringToKeysym(ksym_name.encode("ascii"))
        return x11.XKeysymToKeycode(d, ks) if ks else 0

    def send_key(ksym_name):
        nonlocal shift_on, ctrl_on, alt_on
        kc = keycode(ksym_name)
        if not kc:
            return
        mods = []
        if shift_on:
            mods.append(keycode("Shift_L"))
        if ctrl_on:
            mods.append(keycode("Control_L"))
        if alt_on:
            mods.append(keycode("Alt_L"))
        for m in mods:
            if m:
                xtst.XTestFakeKeyEvent(d, m, 1, 0)
        xtst.XTestFakeKeyEvent(d, kc, 1, 0)
        xtst.XTestFakeKeyEvent(d, kc, 0, 0)
        for m in reversed(mods):
            if m:
                xtst.XTestFakeKeyEvent(d, m, 0, 0)
        x11.XFlush(d)
        shift_on = False
        ctrl_on = False
        alt_on = False

    x11.XMapRaised(d, win)
    redraw()

    import select as _sel
    xfd = x11.XConnectionNumber(d)
    last_raise = time.monotonic()
    ev = XEvent()
    while True:
        if greeter_mode and x11.XPending(d) == 0:
            r, _, _ = _sel.select([xfd], [], [], 0.5)
            now = time.monotonic()
            if now - last_raise >= 0.5:
                x11.XMapRaised(d, win)
                x11.XFlush(d)
                last_raise = now
            if not r:
                continue
        x11.XNextEvent(d, ctypes.byref(ev))
        if ev.type == Expose:
            if greeter_mode:
                x11.XMapRaised(d, win)
            redraw()
        elif ev.type == ButtonPress and ev.xbutton.button == 1:
            px, py = ev.xbutton.x, ev.xbutton.y
            if not greeter_mode:
                if in_rect(px, py, renderer.close_rect):
                    try:
                        os.unlink(pid_file_path())
                    except OSError:
                        pass
                    sys.exit(0)
                if in_rect(px, py, renderer.min_rect):
                    on_top = not on_top
                    win_y = 0 if on_top else (scr_h - win_h)
                    x11.XMoveWindow(d, win, win_x, win_y)
                    x11.XMapRaised(d, win)
                    redraw()
                    continue
            k = renderer.hit_key(px, py)
            if k:
                pressed_key = k
                ks = k["ksym"]
                if ks == "__options__":
                    # Flip top/bottom screen on Options tap in desktop mode
                    if not greeter_mode:
                        on_top = not on_top
                        win_y = 0 if on_top else (scr_h - win_h)
                        x11.XMoveWindow(d, win, win_x, win_y)
                        x11.XMapRaised(d, win)
                elif ks == "Shift_L":
                    shift_on = not shift_on
                elif ks == "Caps_Lock":
                    caps_on = not caps_on
                    send_key("Caps_Lock")
                elif ks == "Control_L":
                    ctrl_on = not ctrl_on
                elif ks == "Alt_L":
                    alt_on = not alt_on
                else:
                    send_key(ks)
                redraw()
        elif ev.type == ButtonRelease and ev.xbutton.button == 1:
            if pressed_key is not None:
                pressed_key = None
                redraw()


# --- typing ------------------------------------------------------------------

# X keysym name -> evdev key name; US positions, as the key legends are.
KEYCODES = {c: "KEY_" + c.upper() for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
KEYCODES.update({"F%d" % n: "KEY_F%d" % n for n in range(1, 13)})
KEYCODES.update({
    "grave": "KEY_GRAVE", "minus": "KEY_MINUS", "equal": "KEY_EQUAL",
    "bracketleft": "KEY_LEFTBRACE", "bracketright": "KEY_RIGHTBRACE", "backslash": "KEY_BACKSLASH",
    "semicolon": "KEY_SEMICOLON", "apostrophe": "KEY_APOSTROPHE", "comma": "KEY_COMMA",
    "period": "KEY_DOT", "slash": "KEY_SLASH", "space": "KEY_SPACE", "Tab": "KEY_TAB",
    "BackSpace": "KEY_BACKSPACE", "Return": "KEY_ENTER", "Escape": "KEY_ESC", "Delete": "KEY_DELETE",
    "Home": "KEY_HOME", "End": "KEY_END", "Prior": "KEY_PAGEUP", "Next": "KEY_PAGEDOWN",
    "Up": "KEY_UP", "Down": "KEY_DOWN", "Left": "KEY_LEFT", "Right": "KEY_RIGHT",
    "Shift_L": "KEY_LEFTSHIFT", "Control_L": "KEY_LEFTCTRL", "Alt_L": "KEY_LEFTALT",
    "Super_L": "KEY_LEFTMETA", "Caps_Lock": "KEY_CAPSLOCK",
})


class Typist:
    """Types keysym names, with modifiers, on a uinput keyboard or through XTest."""

    def __init__(self, x11, xtst, d):
        self.x11, self.xtst, self.d = x11, xtst, d
        self.ui = None
        try:
            from evdev import UInput, ecodes
            self.ecodes = ecodes
            keys = sorted({ecodes.ecodes[name] for name in KEYCODES.values()})
            self.ui = UInput({ecodes.EV_KEY: keys}, name="rgds-osk")
        except Exception as error:
            print("rgds-osk: no uinput, typing reaches X11 windows only:", error, file=sys.stderr)

    def _event(self, keysym, down):
        if self.ui:
            self.ui.write(self.ecodes.EV_KEY, self.ecodes.ecodes[KEYCODES[keysym]], down)
            self.ui.syn()
            return
        ks = self.x11.XStringToKeysym(keysym.encode("ascii"))
        kc = self.x11.XKeysymToKeycode(self.d, ks) if ks else 0
        if kc:
            self.xtst.XTestFakeKeyEvent(self.d, kc, down, 0)
            self.x11.XFlush(self.d)

    def tap(self, keysym, mods=()):
        if keysym not in KEYCODES:
            return
        for m in mods:
            self._event(m, 1)
        self._event(keysym, 1)
        self._event(keysym, 0)
        for m in reversed(mods):
            self._event(m, 0)


# --- the XP keyboard -----------------------------------------------------------

XP_H = 240  # half of a screen
XP_ASSETS = "/var/lib/rgds-setup/xp-assets"

SHIFTED = dict(zip('!@#$%^&*()_+?:"<>{}|~', (
    "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "minus", "equal", "slash", "semicolon",
    "apostrophe", "comma", "period", "bracketleft", "bracketright", "backslash", "grave")))
PLAIN = {"-": "minus", "=": "equal", "/": "slash", ";": "semicolon", "'": "apostrophe", ",": "comma",
         ".": "period", "[": "bracketleft", "]": "bracketright", "\\": "backslash", "`": "grave"}
NAMED = {"Bksp": "BackSpace", "Enter": "Return", "Space": "space", "Tab": "Tab", "Esc": "Escape",
         "Del": "Delete", "Home": "Home", "End": "End", "PgUp": "Prior", "PgDn": "Next",
         "Win": "Super_L", "<-": "Left", "->": "Right", "Up": "Up", "Dn": "Down"}
NAMED.update({"F%d" % n: "F%d" % n for n in range(1, 13)})


def load_ui_common():
    import importlib.util
    spec = importlib.util.spec_from_file_location("rgds_ui_common", "/usr/local/sbin/rgds-ui-common.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def xp_keyboard(ui, greeter_mode):
    """The wizard's TouchKeyboard with the keys a desktop needs."""
    window_keys = [] if greeter_mode else [("Move", 1.3), ("Hide", 1.3)]
    wide = 4.1 if window_keys else 6.7

    def bottom(page_key, mod, left, right):
        return [(page_key, 1.5), ("Tab", 1.2), (mod, 1.2), ("Space", wide), (left, 1), (right, 1)] + window_keys

    def keys(text):
        return [(c, 1) for c in text]

    class Keyboard(ui.TouchKeyboard):
        page = 0
        ALPHA = ui.TouchKeyboard.ALPHA_ROWS[:3] + [bottom("123", "Ctrl", "<-", "->")]
        SYMBOLS = ui.TouchKeyboard.SYM_ROWS[:2] + [
            [("#+=", 1.5)] + keys("-_=+/?:.,'"),
            bottom("ABC", "Alt", "Up", "Dn"),
        ]
        MORE = [
            keys("`~[]{}\\|<>") + [("Bksp", 1.7)],
            keys('";') + [(k, 1) for k in ("Esc", "Del", "Home", "End", "PgUp", "PgDn", "Win")] + [("Enter", 1.7)],
            [("123", 1.5)] + [(k, 1) for k in ("F1", "F2", "F3", "F4", "F5", "F11", "F12")],
            bottom("ABC", "Alt", "Up", "Dn"),
        ]

        def rows(self):
            return (self.ALPHA, self.SYMBOLS, self.MORE)[self.page]

        def hit(self, x, y):
            for (x1, y1, x2, y2), label in self._rects:
                if x1 <= x <= x2 and y1 <= y <= y2:
                    return label
            return None

    return Keyboard


def set_utility_window(x11, d, win):
    """Tell the compositor that this window never wants the keyboard."""
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]

    def put(prop, kind, values):
        data = (ctypes.c_ulong * len(values))(*values)
        x11.XChangeProperty(d, win, prop, kind, 32, 0, data, len(values))

    def atom(name):
        return x11.XInternAtom(d, name, 0)

    put(atom(b"_NET_WM_WINDOW_TYPE"), 4, [atom(b"_NET_WM_WINDOW_TYPE_UTILITY")])  # 4: XA_ATOM
    put(35, 35, [1, 0, 0, 0, 0, 0, 0, 0, 0])  # WM_HINTS: input = False


def login_backdrop(x11, d, scr, root, y, height):
    """XP's own wallpaper over the part of the login's bottom screen above the keyboard.

    As the window's background the X server repaints it by itself. Returns the
    window, or None (the screen stays black there) without the picture.
    """
    import glob
    from PIL import Image

    try:
        # where the shell's setup unpacks it from the owner's disc
        with Image.open(glob.glob("/home/*/win4wine/.local/assets/web/wallpaper/bliss.jpg")[0],
                        formats=("JPEG",)) as f:
            img = f.convert("RGB").resize((640, 480), Image.LANCZOS)
    except (IndexError, OSError, ValueError):
        return None
    top = (480 - height) * 3 // 4       # sky and hill both
    data = img.crop((0, top, 640, top + height)).convert("RGBA").tobytes("raw", "BGRA")
    depth, visual = x11.XDefaultDepth(d, scr), x11.XDefaultVisual(d, scr)
    attrs = XSetWindowAttributes()
    attrs.override_redirect = 1
    win = x11.XCreateWindow(d, root, 0, y, 640, height, 0, depth, 1, visual,
                            CWOverrideRedirect, ctypes.byref(attrs))
    buf = ctypes.create_string_buffer(data, len(data))
    ximg = x11.XCreateImage(d, visual, depth, 2, 0, ctypes.c_void_p(ctypes.addressof(buf)),
                            640, height, 32, 0)
    if not ximg:
        return None
    pixmap = x11.XCreatePixmap(d, win, 640, height, depth)
    x11.XPutImage(d, pixmap, x11.XCreateGC(d, pixmap, 0, None), ximg, 0, 0, 0, 0, 640, height)
    x11.XFree(ximg)
    x11.XSetWindowBackgroundPixmap(d, win, pixmap)
    x11.XStoreName(d, win, b"rgds-osk-backdrop")
    x11.XMapRaised(d, win)
    return win


def run_xp_osk(x11, xtst, d, scr, root, scr_w, scr_h, greeter_mode, start_top):
    import select
    from PIL import Image, ImageDraw

    ui = load_ui_common()
    kb = xp_keyboard(ui, greeter_mode)(
        y_top=0, y_bot=XP_H,
        font_key=ui.load_xp_font(XP_ASSETS, "tahomabd.ttf", 14),
        font_mod=ui.load_xp_font(XP_ASSETS, "tahomabd.ttf", 12))
    typist = Typist(x11, xtst, d)
    stacked = scr_h >= 640
    low = scr_h - XP_H
    high = (scr_h // 2 - XP_H) if stacked else 0  # the lower half of the top screen
    on_top = start_top and not greeter_mode

    attrs = XSetWindowAttributes()
    attrs.override_redirect = 1
    attrs.background_pixel = COL_BG
    attrs.event_mask = ExposureMask | ButtonPressMask | ButtonReleaseMask
    depth = x11.XDefaultDepth(d, scr)
    visual = x11.XDefaultVisual(d, scr)
    win = x11.XCreateWindow(
        d, root, 0, high if on_top else low, 640, XP_H, 0, depth, 1, visual,
        CWOverrideRedirect | CWBackPixel | CWEventMask, ctypes.byref(attrs))
    x11.XStoreName(d, win, b"rgds-osk")
    set_utility_window(x11, d, win)
    gc = x11.XCreateGC(d, win, 0, None)

    ctrl = alt = False
    pressed = None

    def redraw():
        kb.held = {name for name, on in (("Ctrl", ctrl), ("Alt", alt)) if on}
        if pressed:
            kb.held.add(pressed)
        img = Image.new("RGB", (640, XP_H))
        kb.draw(ImageDraw.Draw(img))
        data = img.convert("RGBA").tobytes("raw", "BGRA")
        buf = ctypes.create_string_buffer(data, len(data))
        ximg = x11.XCreateImage(d, visual, depth, 2, 0, ctypes.c_void_p(ctypes.addressof(buf)), 640, XP_H, 32, 0)
        if ximg:
            x11.XPutImage(d, win, gc, ximg, 0, 0, 0, 0, 640, XP_H)
            x11.XFree(ximg)
        x11.XFlush(d)

    def press(label):
        nonlocal ctrl, alt, on_top
        if label == "Hide":
            try:
                os.unlink(pid_file_path())
            except OSError:
                pass
            sys.exit(0)
        if label == "Move":
            on_top = not on_top
            x11.XMoveWindow(d, win, 0, high if on_top else low)
            x11.XMapRaised(d, win)
        elif label in ("123", "ABC", "#+="):
            kb.page = {"123": 1, "ABC": 0, "#+=": 2}[label]
            kb.shift = False
        elif label == "Shift":
            kb.shift = not kb.shift
        elif label == "Ctrl":
            ctrl = not ctrl
        elif label == "Alt":
            alt = not alt
        else:
            mods = [m for m, on in (("Control_L", ctrl), ("Alt_L", alt)) if on]
            if label in SHIFTED:
                keysym, shift = SHIFTED[label], True
            elif label in PLAIN:
                keysym, shift = PLAIN[label], False
            elif label in NAMED:
                keysym, shift = NAMED[label], kb.shift
            else:  # a letter or a digit
                keysym, shift = label.lower(), label.isupper()
            typist.tap(keysym, (["Shift_L"] if shift else []) + mods)
            kb.shift = ctrl = alt = False

    backdrop = None
    if greeter_mode and stacked:
        backdrop = login_backdrop(x11, d, scr, root, scr_h // 2, low - scr_h // 2)
    order = (ctypes.c_ulong * 2)(win, backdrop or 0)
    x11.XMapRaised(d, win)
    redraw()
    xfd = x11.XConnectionNumber(d)
    last_raise = time.monotonic()
    ev = XEvent()
    while True:
        if greeter_mode and x11.XPending(d) == 0:
            ready, _, _ = select.select([xfd], [], [], 0.5)
            if time.monotonic() - last_raise >= 0.5:
                x11.XMapRaised(d, win)
                if backdrop:
                    x11.XRestackWindows(d, order, 2)    # right behind the keyboard
                x11.XFlush(d)
                last_raise = time.monotonic()
            if not ready:
                continue
        x11.XNextEvent(d, ctypes.byref(ev))
        if ev.type == Expose:
            redraw()
        elif ev.type == ButtonPress and ev.xbutton.button == 1:
            label = kb.hit(ev.xbutton.x, ev.xbutton.y)
            if label:
                pressed = label
                press(label)
                redraw()
        elif ev.type == ButtonRelease and ev.xbutton.button == 1 and pressed:
            pressed = None
            redraw()


def main():
    args = set(sys.argv[1:])
    greeter_mode = "--greeter" in args
    toggle_mode = "--toggle" in args
    start_top = "--top" in args
    show_trackpad = ("--pad" in args) and not greeter_mode
    theme = detect_theme(sys.argv)

    if not greeter_mode:
        killed = kill_existing()
        if toggle_mode and killed:
            sys.exit(0)
        pf = pid_file_path()
        with open(pf, "w") as f:
            f.write(f"{os.getpid()}\n")

        # SIGTERM keeps its default: a Python handler would wait in XNextEvent
        # until the next tap, and a second --toggle would not close this one.
        signal.signal(signal.SIGINT, signal.SIG_DFL)

    x11, xtst = load_libs()
    d = None
    for _ in range(30):
        d = x11.XOpenDisplay(None)
        if d:
            break
        time.sleep(0.2)
    if not d:
        sys.exit(1)

    scr = x11.XDefaultScreen(d)
    root = x11.XRootWindow(d, scr)
    scr_w = x11.XDisplayWidth(d, scr)
    scr_h = x11.XDisplayHeight(d, scr)

    if theme == "win7" and not show_trackpad:
        try:
            run_win7_aero_osk(x11, xtst, d, scr, root, scr_w, scr_h, greeter_mode, start_top)
            return
        except Exception:
            pass

    if not show_trackpad:
        run_xp_osk(x11, xtst, d, scr, root, scr_w, scr_h, greeter_mode, start_top)
        return

    typist = Typist(x11, xtst, d)
    win_w = scr_w if scr_w >= 320 else WIN_W
    win_h = (scr_h // 2) if scr_h >= 640 else (scr_h if scr_h >= 240 else WIN_H)
    on_top = start_top and not greeter_mode
    win_x = 0
    win_y = 0 if on_top else (scr_h - win_h)

    attrs = XSetWindowAttributes()
    attrs.override_redirect = 1
    attrs.background_pixel = COL_BG
    attrs.event_mask = ExposureMask | ButtonPressMask | ButtonReleaseMask | PointerMotionMask | Button1MotionMask

    depth = x11.XDefaultDepth(d, scr)
    win = x11.XCreateWindow(
        d, root, win_x, win_y, win_w, win_h, 0,
        depth, 1, x11.XDefaultVisual(d, scr),
        CWOverrideRedirect | CWBackPixel | CWEventMask, ctypes.byref(attrs),
    )
    x11.XStoreName(d, win, b"rgds-osk")
    pm = x11.XCreatePixmap(d, root, win_w, win_h, depth)
    gc = x11.XCreateGC(d, pm, 0, None)

    font_char_w = 8
    font_ascent = 10
    font_candidates = (
        (b"10x20", 10, 14),
        (b"9x15bold", 9, 12),
        (b"8x13bold", 8, 10),
        (b"fixed", 6, 10),
    )
    for font_name, cw, asc in font_candidates:
        finfo = x11.XLoadQueryFont(d, font_name)
        if finfo:
            fid = x11.XLoadFont(d, font_name)
            if fid:
                x11.XSetFont(d, gc, fid)
                font_char_w = cw
                font_ascent = asc
            break

    title_h = 28
    CLOSE_RECT = (win_w - 64, 3, 58, 22)
    PAD_TOGGLE_RECT = (win_w - 144, 3, 74, 22)
    POS_TOGGLE_RECT = (win_w - 216, 3, 66, 22)

    keys = []
    PAD_RECT = (0, 0, 0, 0)
    LBTN_RECT = (0, 0, 0, 0)
    RBTN_RECT = (0, 0, 0, 0)

    def build_layout():
        nonlocal keys, PAD_RECT, LBTN_RECT, RBTN_RECT
        keys = []
        pad_h = int((win_h - title_h) * 0.28) if show_trackpad else 0
        kb_top = (title_h + pad_h + 10) if show_trackpad else (title_h + 8)
        gap = 4 if show_trackpad else 6
        margin_x = 6
        row_h = max(36, (win_h - kb_top - 8 - gap * (len(ROWS) - 1)) // len(ROWS))
        usable_w = win_w - 2 * margin_x
        for r_idx, row in enumerate(ROWS):
            total_u = sum(item[3] for item in row)
            x_cur = float(margin_x)
            y_top = kb_top + r_idx * (row_h + gap)
            for lbl, slbl, ksym, units, is_mod in row:
                w_px = (usable_w - gap * (len(row) - 1)) * (units / total_u)
                x1 = int(round(x_cur))
                x2 = int(round(x_cur + w_px))
                keys.append({
                    "x": x1, "y": y_top, "w": max(20, x2 - x1), "h": row_h,
                    "lbl": lbl, "slbl": slbl, "ksym": ksym, "is_mod": is_mod,
                })
                x_cur += w_px + gap
        btn_w = max(130, int(win_w * 0.22))
        pad_w = win_w - btn_w - 24
        btn_h = max(20, (pad_h - 6) // 2)
        PAD_RECT = (8, title_h + 4, pad_w, pad_h)
        LBTN_RECT = (16 + pad_w, title_h + 4, btn_w, btn_h)
        RBTN_RECT = (16 + pad_w, title_h + 4 + btn_h + 6, btn_w, max(20, pad_h - btn_h - 6))

    build_layout()

    # State
    shift_on = False
    caps_on = False
    ctrl_on = False
    alt_on = False
    pressed_key = None

    # Virtual cursor on opposite screen when trackpad is active
    cur_x, cur_y = float(win_w // 2), float(win_h // 2)
    pad_active = False
    pad_last_x, pad_last_y = 0, 0
    pad_moved = False
    pending_click_btn = 0

    def in_rect(px, py, rect):
        rx, ry, rw, rh = rect
        return rx <= px < rx + rw and ry <= py < ry + rh

    def draw_bevel(x, y, w, h, fill, sunken=False):
        x11.XSetForeground(d, gc, fill)
        x11.XFillRectangle(d, pm, gc, x, y, w, h)
        tl = COL_DARK if sunken else COL_HILITE
        br = COL_HILITE if sunken else COL_DARK
        x11.XSetForeground(d, gc, tl)
        x11.XDrawLine(d, pm, gc, x, y, x + w - 1, y)
        x11.XDrawLine(d, pm, gc, x, y, x, y + h - 1)
        x11.XSetForeground(d, gc, br)
        x11.XDrawLine(d, pm, gc, x, y + h - 1, x + w - 1, y + h - 1)
        x11.XDrawLine(d, pm, gc, x + w - 1, y, x + w - 1, y + h - 1)

    def draw_centered(x, y, w, h, text, color):
        b = text.encode("ascii", "replace")
        tw = len(b) * font_char_w
        tx = x + max(3, (w - tw) // 2)
        ty = y + (h + font_ascent) // 2
        x11.XSetForeground(d, gc, color)
        x11.XDrawString(d, pm, gc, tx, ty, b, len(b))

    def redraw():
        x11.XSetForeground(d, gc, COL_BG)
        x11.XFillRectangle(d, pm, gc, 0, 0, win_w, win_h)

        # XP Titlebar
        x11.XSetForeground(d, gc, COL_TITLE)
        x11.XFillRectangle(d, pm, gc, 0, 0, win_w, title_h)
        title = b"RG DS Touch Keyboard" if greeter_mode else b"RG DS Touch Keyboard (L2 to Hide)"
        x11.XSetForeground(d, gc, COL_TITLE_TXT)
        x11.XDrawString(d, pm, gc, 10, 19, title, len(title))
        if not greeter_mode:
            draw_bevel(*POS_TOGGLE_RECT, COL_KEY_MOD, False)
            draw_centered(*POS_TOGGLE_RECT, "Bot" if on_top else "Top", COL_KEY_TXT)
            draw_bevel(*PAD_TOGGLE_RECT, COL_KEY_ACTIVE if show_trackpad else COL_KEY_MOD, show_trackpad)
            draw_centered(*PAD_TOGGLE_RECT, "-Pad" if show_trackpad else "+Pad", COL_KEY_TXT_ACT if show_trackpad else COL_KEY_TXT)
            draw_bevel(*CLOSE_RECT, COL_CLOSE, False)
            draw_centered(*CLOSE_RECT, "Hide", COL_TITLE_TXT)

        # Trackpad surface (optional)
        if show_trackpad:
            draw_bevel(*PAD_RECT, COL_PAD_BG, sunken=True)
            draw_centered(*PAD_RECT, "TRACKPAD (Drag to move cursor, tap to click)", 0x99B4D1)
            draw_bevel(*LBTN_RECT, COL_KEY, False)
            draw_centered(*LBTN_RECT, "Left Click", COL_KEY_TXT)
            draw_bevel(*RBTN_RECT, COL_KEY, False)
            draw_centered(*RBTN_RECT, "Right Click", COL_KEY_TXT)

        # Keys
        for k in keys:
            active = (
                k is pressed_key
                or (k["ksym"] == "Shift_L" and shift_on)
                or (k["ksym"] == "Caps_Lock" and caps_on)
                or (k["ksym"] == "Control_L" and ctrl_on)
                or (k["ksym"] == "Alt_L" and alt_on)
            )
            fill = COL_KEY_ACTIVE if active else (COL_KEY_MOD if k["is_mod"] else COL_KEY)
            fg = COL_KEY_TXT_ACT if active else COL_KEY_TXT
            draw_bevel(k["x"], k["y"], k["w"], k["h"], fill, sunken=active)
            use_shift = shift_on ^ (caps_on and len(k["lbl"]) == 1 and k["lbl"].isalpha())
            lbl = k["slbl"] if use_shift else k["lbl"]
            draw_centered(k["x"], k["y"], k["w"], k["h"], lbl, fg)
        x11.XSetWindowBackgroundPixmap(d, win, pm)
        x11.XClearWindow(d, win)
        x11.XFlush(d)

    def send_key(ksym_name):
        nonlocal shift_on, ctrl_on, alt_on
        typist.tap(ksym_name, [m for m, on in (("Shift_L", shift_on), ("Control_L", ctrl_on), ("Alt_L", alt_on)) if on])
        # Auto-release one-shot Shift/Ctrl/Alt
        shift_on = False
        ctrl_on = False
        alt_on = False

    def move_target_cursor(x, y):
        y_off = (scr_h - win_h) if on_top else 0
        xtst.XTestFakeMotionEvent(d, scr, int(x), int(y + y_off), 0)
        x11.XFlush(d)

    def click_target(button):
        move_target_cursor(cur_x, cur_y)
        xtst.XTestFakeButtonEvent(d, button, 1, 0)
        xtst.XTestFakeButtonEvent(d, button, 0, 0)
        x11.XFlush(d)

    x11.XMapRaised(d, win)
    redraw()

    import select as _sel
    xfd = x11.XConnectionNumber(d)
    last_raise = time.monotonic()
    ev = XEvent()
    while True:
        if greeter_mode and x11.XPending(d) == 0:
            r, _, _ = _sel.select([xfd], [], [], 0.5)
            now = time.monotonic()
            if now - last_raise >= 0.5:
                x11.XMapRaised(d, win)
                x11.XFlush(d)
                last_raise = now
            if not r:
                continue
        x11.XNextEvent(d, ctypes.byref(ev))
        if ev.type == Expose:
            if greeter_mode:
                x11.XMapRaised(d, win)
            redraw()
        elif ev.type == ButtonPress and ev.xbutton.button == 1:
            px, py = ev.xbutton.x, ev.xbutton.y
            if not greeter_mode:
                if in_rect(px, py, CLOSE_RECT):
                    try:
                        os.unlink(pid_file_path())
                    except OSError:
                        pass
                    sys.exit(0)
                if in_rect(px, py, POS_TOGGLE_RECT):
                    on_top = not on_top
                    win_y = 0 if on_top else (scr_h - win_h)
                    x11.XMoveWindow(d, win, win_x, win_y)
                    x11.XMapRaised(d, win)
                    redraw()
                    continue
                if in_rect(px, py, PAD_TOGGLE_RECT):
                    show_trackpad = not show_trackpad
                    build_layout()
                    redraw()
                    continue
            if show_trackpad:
                if in_rect(px, py, PAD_RECT):
                    pad_active = True
                    pad_last_x, pad_last_y = px, py
                    pad_moved = False
                    continue
                if in_rect(px, py, LBTN_RECT):
                    pending_click_btn = 1
                    continue
                if in_rect(px, py, RBTN_RECT):
                    pending_click_btn = 3
                    continue
            for k in keys:
                if in_rect(px, py, (k["x"], k["y"], k["w"], k["h"])):
                    pressed_key = k
                    ks = k["ksym"]
                    if ks == "Shift_L":
                        shift_on = not shift_on
                    elif ks == "Caps_Lock":
                        caps_on = not caps_on
                        send_key("Caps_Lock")
                    elif ks == "Control_L":
                        ctrl_on = not ctrl_on
                    elif ks == "Alt_L":
                        alt_on = not alt_on
                    else:
                        send_key(ks)
                    redraw()
                    break
        elif ev.type == MotionNotify and pad_active:
            px, py = ev.xmotion.x, ev.xmotion.y
            if not in_rect(px, py, PAD_RECT):
                continue
            dx = (px - pad_last_x) * 1.4
            dy = (py - pad_last_y) * 1.4
            if abs(dx) > 2 or abs(dy) > 2:
                pad_moved = True
            pad_last_x, pad_last_y = px, py
            cur_x = max(0.0, min(float(win_w - 1), cur_x + dx))
            cur_y = max(0.0, min(float(win_h - 1), cur_y + dy))
            move_target_cursor(cur_x, cur_y)
        elif ev.type == ButtonRelease and ev.xbutton.button == 1:
            if pending_click_btn:
                btn = pending_click_btn
                pending_click_btn = 0
                click_target(btn)
            if pad_active:
                pad_active = False
                if not pad_moved:
                    click_target(1)
            if pressed_key is not None:
                pressed_key = None
                redraw()


if __name__ == "__main__":
    main()
