#!/usr/bin/env python3
"""
Anbernic RG DS Windows XP System Tray Companion & Dual-Screen Window Manager.

Runs inside the user's X11 session (~12 MB RAM, pure Gio/GLib + ctypes X11):
  1. Registers TWO native Windows XP notification-area icons via Win4Wine's
     org.kde.StatusNotifierWatcher (bridge/tray):
       - Touch Keyboard icon: 1-tap toggles rgds-osk.py (never steals focus!)
       - Dual-Screen icon: 1-tap XP popup menu to snap active window to
         Top Screen (640x480), Bottom Screen (640x480), Span Both (640x960),
         Swap Top <-> Bottom, or switch Split Dual <-> Unified live!
  2. Listens for RG DS Desktop-mode shoulder hotkeys via X11 XGrabKey:
       - L1 (F13): Snap active window -> Top Screen (640x480)
       - R1 (F14): Snap active window -> Bottom Screen (640x480)
       - L2 (F15): Toggle Touch Keyboard ON/OFF
       - R2 (F16): Stretch active window -> Both Screens (640x960)
"""
import ctypes
import ctypes.util
import os
import signal
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

MODE_PREF_FILE = os.path.expanduser("~/.config/rgds-display-mode")
XBOX_MODE_FILE = "/run/rgds-gamepad-mode"
MOUSE_MODE_FILE = "/run/rgds-mouse-mode"
OSK_BIN = "/usr/local/bin/rgds-osk.py"

ITEM_XML = """<node>
<interface name="org.kde.StatusNotifierItem">
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="IconThemePath" type="s" access="read"/>
  <property name="IconPixmap" type="a(iiay)" access="read"/>
  <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <signal name="NewIcon"/>
  <signal name="NewStatus"><arg type="s"/></signal>
  <signal name="NewToolTip"/>
</interface>
<interface name="com.canonical.dbusmenu">
  <method name="GetLayout">
    <arg type="i" direction="in"/>
    <arg type="i" direction="in"/>
    <arg type="as" direction="in"/>
    <arg type="u" direction="out"/>
    <arg type="(ia{sv}av)" direction="out"/>
  </method>
  <method name="AboutToShow">
    <arg type="i" direction="in"/>
    <arg type="b" direction="out"/>
  </method>
  <method name="Event">
    <arg type="i" direction="in"/>
    <arg type="s" direction="in"/>
    <arg type="v" direction="in"/>
    <arg type="u" direction="in"/>
  </method>
</interface>
</node>"""


# ---------------------------------------------------------------------------
# Crisp 16x16 ARGB pixel-art XP Notification Area icons (network byte order)
# ---------------------------------------------------------------------------

def make_icon(grid, palette):
    buf = bytearray(16 * 16 * 4)
    for y in range(16):
        row = grid[y]
        for x in range(16):
            argb = palette.get(row[x], (0, 0, 0, 0))
            off = (y * 16 + x) * 4
            buf[off : off + 4] = bytes(argb)
    return bytes(buf)


KB_ICON = make_icon(
    [
        "................",
        "................",
        "................",
        ".BBBBBBBBBBBBBB.",
        ".BWWWWWWWWWWWWB.",
        ".BWKKWKKWKKWKKB.",
        ".BWWWWWWWWWWWWB.",
        ".BWKKWKKWKKWKKB.",
        ".BWWWWWWWWWWWWB.",
        ".BWWKWWWWWWKWWB.",
        ".BWWKKKKKKKKWWB.",
        ".BWWWWWWWWWWWWB.",
        ".DDDDDDDDDDDDDD.",
        "................",
        "................",
        "................",
    ],
    {
        ".": (0, 0, 0, 0),
        "B": (255, 25, 65, 145),     # XP dark blue border
        "D": (255, 18, 45, 105),     # Bottom shadow
        "W": (255, 245, 244, 238),   # Crisp XP Luna ivory
        "K": (255, 60, 115, 200),    # XP blue keys
    },
)

SCREEN_ICON = make_icon(
    [
        "................",
        "..BBBBBBBBBBBB..",
        "..BCCCCCCCCCCB..",
        "..BCSSSSSSSSCB..",
        "..BCSSSSSSSSCB..",
        "..BCCCCCCCCCCB..",
        "..BBBBBBBBBBBB..",
        "....HHHHHHHH....",
        "..BBBBBBBBBBBB..",
        "..BCCCCCCCCCCB..",
        "..BCGGGGGGGGCB..",
        "..BCGGGGGGGGCB..",
        "..BCCCCCCCCCCB..",
        "..BBBBBBBBBBBB..",
        "................",
        "................",
    ],
    {
        ".": (0, 0, 0, 0),
        "B": (255, 20, 48, 105),     # DS shell frame
        "H": (255, 180, 185, 195),   # DS hinge
        "C": (255, 235, 242, 255),   # Inner bezel highlight
        "S": (255, 58, 138, 238),    # Top screen XP sky blue
        "G": (255, 92, 184, 92),     # Bottom screen XP bliss green
    },
)


# ---------------------------------------------------------------------------
# Pure ctypes X11 Window Manager helper + Global Hotkey listener
# ---------------------------------------------------------------------------

PropertyChangeMask = 1 << 22
KeyPressMask = 1 << 0
SubstructureRedirectMask = 1 << 20
SubstructureNotifyMask = 1 << 19
KeyPress = 2
PropertyNotify = 28
ClientMessage = 33
GrabModeAsync = 1
AnyPropertyType = 0


class XKeyEvent(ctypes.Structure):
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
        ("keycode", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
    ]


class XPropertyEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("atom", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("state", ctypes.c_int),
    ]


class XClientMessageData(ctypes.Union):
    _fields_ = [("b", ctypes.c_char * 20), ("s", ctypes.c_short * 10), ("l", ctypes.c_long * 5)]


class XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("data", XClientMessageData),
    ]


class XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xkey", XKeyEvent),
        ("xproperty", XPropertyEvent),
        ("xclient", XClientMessageEvent),
        ("pad", ctypes.c_long * 24),
    ]


class XWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int), ("y", ctypes.c_int),
        ("width", ctypes.c_int), ("height", ctypes.c_int),
        ("border_width", ctypes.c_int), ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p), ("root", ctypes.c_ulong),
        ("c_class", ctypes.c_int), ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong), ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int), ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int), ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long), ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long), ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    ]


X11ErrorHandler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def _ignore_x_error(dpy, err):
    return 0


_ERR_CB = X11ErrorHandler(_ignore_x_error)


class X11Controller:
    def __init__(self, on_hotkey):
        self.on_hotkey = on_hotkey
        self.lock = threading.Lock()
        self.last_app_win = 0
        self.x11 = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
        x = self.x11
        x.XInitThreads.argtypes = []
        x.XInitThreads.restype = ctypes.c_int
        x.XInitThreads()
        x.XSetErrorHandler.argtypes = [X11ErrorHandler]
        x.XSetErrorHandler.restype = ctypes.c_void_p
        x.XSetErrorHandler(_ERR_CB)

        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XDefaultScreen.argtypes = [ctypes.c_void_p]
        x.XDefaultScreen.restype = ctypes.c_int
        x.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XRootWindow.restype = ctypes.c_ulong
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x.XInternAtom.restype = ctypes.c_ulong
        x.XGetWindowProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long,
            ctypes.c_int, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p),
        ]
        x.XGetWindowProperty.restype = ctypes.c_int
        x.XFree.argtypes = [ctypes.c_void_p]
        x.XSelectInput.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long]
        x.XStringToKeysym.argtypes = [ctypes.c_char_p]
        x.XStringToKeysym.restype = ctypes.c_ulong
        x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        x.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(XEvent)]
        x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.POINTER(XEvent)]
        x.XMoveResizeWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        x.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XGetWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XWindowAttributes)]
        x.XGetWindowAttributes.restype = ctypes.c_int
        x.XTranslateCoordinates.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_ulong),
        ]
        x.XTranslateCoordinates.restype = ctypes.c_int
        x.XFlush.argtypes = [ctypes.c_void_p]
        x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]

        self.dpy = None
        for _ in range(30):
            self.dpy = x.XOpenDisplay(None)
            if self.dpy:
                break
            time.sleep(0.25)
        if not self.dpy:
            raise RuntimeError("Cannot open X11 display")
        self.scr = x.XDefaultScreen(self.dpy)
        self.root = x.XRootWindow(self.dpy, self.scr)

        # Atoms
        self.A_ACTIVE = self._atom("_NET_ACTIVE_WINDOW")
        self.A_CLIENT_LIST = self._atom("_NET_CLIENT_LIST")
        self.A_CLIENTS = self._atom("_NET_CLIENT_LIST_STACKING")
        self.A_STATE = self._atom("_NET_WM_STATE")
        self.A_MAX_V = self._atom("_NET_WM_STATE_MAXIMIZED_VERT")
        self.A_MAX_H = self._atom("_NET_WM_STATE_MAXIMIZED_HORZ")
        self.A_FULL = self._atom("_NET_WM_STATE_FULLSCREEN")
        self.A_WTYPE = self._atom("_NET_WM_WINDOW_TYPE")
        self.A_T_DESK = self._atom("_NET_WM_WINDOW_TYPE_DESKTOP")
        self.A_T_DOCK = self._atom("_NET_WM_WINDOW_TYPE_DOCK")
        self.A_NAME = self._atom("_NET_WM_NAME")
        self.A_WM_NAME = self._atom("WM_NAME")
        self.A_WM_CLASS = self._atom("WM_CLASS")
        self.A_UTF8 = self._atom("UTF8_STRING")

        # Separate X connection for outgoing commands so event loop never blocks them
        self.cmd_dpy = x.XOpenDisplay(None)
        self.key_map = {}
        self.seen_clients = set(self._get_prop_u32(self.dpy, self.root, self.A_CLIENT_LIST))
        self._init_hotkeys()
        self._refresh_active()

    def _atom(self, name):
        return self.x11.XInternAtom(self.dpy, name.encode("ascii"), 0)

    def _get_prop_u32(self, dpy, win, prop):
        atype = ctypes.c_ulong()
        aformat = ctypes.c_int()
        nitems = ctypes.c_ulong()
        after = ctypes.c_ulong()
        data = ctypes.c_void_p()
        rc = self.x11.XGetWindowProperty(
            dpy, win, prop, 0, 1024, 0, AnyPropertyType,
            ctypes.byref(atype), ctypes.byref(aformat),
            ctypes.byref(nitems), ctypes.byref(after), ctypes.byref(data),
        )
        if rc != 0 or not data.value or nitems.value == 0:
            if data.value:
                self.x11.XFree(data)
            return []
        try:
            arr = (ctypes.c_ulong * nitems.value).from_address(data.value)
            return list(arr)
        finally:
            self.x11.XFree(data)

    def _get_win_name(self, dpy, win):
        for prop in (self.A_NAME, self.A_WM_NAME):
            atype = ctypes.c_ulong()
            aformat = ctypes.c_int()
            nitems = ctypes.c_ulong()
            after = ctypes.c_ulong()
            data = ctypes.c_void_p()
            rc = self.x11.XGetWindowProperty(
                dpy, win, prop, 0, 256, 0, AnyPropertyType,
                ctypes.byref(atype), ctypes.byref(aformat),
                ctypes.byref(nitems), ctypes.byref(after), ctypes.byref(data),
            )
            if rc == 0 and data.value and nitems.value > 0:
                try:
                    raw = ctypes.string_at(data.value, nitems.value)
                    return raw.decode("utf-8", "replace").strip("\x00").strip()
                finally:
                    self.x11.XFree(data)
            elif data.value:
                self.x11.XFree(data)
        return ""

    def _win_geom(self, dpy, win):
        attr = XWindowAttributes()
        if not self.x11.XGetWindowAttributes(dpy, win, ctypes.byref(attr)):
            return None
        if attr.map_state != 2:  # IsViewable
            return None
        rx, ry = ctypes.c_int(), ctypes.c_int()
        child = ctypes.c_ulong()
        self.x11.XTranslateCoordinates(dpy, win, self.root, 0, 0, ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(child))
        return (rx.value, ry.value, attr.width, attr.height)

    def _is_manageable_app(self, dpy, win):
        if not win or win == self.root:
            return False
        wtypes = self._get_prop_u32(dpy, win, self.A_WTYPE)
        if self.A_T_DESK in wtypes or self.A_T_DOCK in wtypes:
            return False
        name = self._get_win_name(dpy, win)
        if name in ("Program Manager", "rgds-osk", "Start", "Shell_TrayWnd"):
            return False
        g = self._win_geom(dpy, win)
        if not g:
            return False
        x, y, w, h = g
        # Ignore thin taskbar strips or tiny helper windows
        if h <= 45 and y >= 900:
            return False
        if w < 80 or h < 60:
            return False
        return True

    def _refresh_active(self):
        vals = self._get_prop_u32(self.dpy, self.root, self.A_ACTIVE)
        if vals and self._is_manageable_app(self.dpy, vals[0]):
            self.last_app_win = vals[0]

    def _init_hotkeys(self):
        self.x11.XSelectInput(self.dpy, self.root, PropertyChangeMask | KeyPressMask)
        hotkeys = {
            # F13 to F16 have these names in the usual X keyboard map
            "XF86Tools": "snap_top",      # L1
            "XF86Launch5": "snap_bottom",  # R1
            "XF86Launch6": "toggle_osk",   # L2
            "XF86Launch7": "snap_both",    # R2
        }
        mod_masks = (0, 2, 16, 18)  # None, CapsLock, NumLock, Both
        for ksym_name, action in hotkeys.items():
            ks = self.x11.XStringToKeysym(ksym_name.encode("ascii"))
            kc = self.x11.XKeysymToKeycode(self.dpy, ks) if ks else 0
            if kc:
                self.key_map[kc] = action
                for m in mod_masks:
                    self.x11.XGrabKey(self.dpy, kc, m, self.root, 0, GrabModeAsync, GrabModeAsync)
        self.x11.XFlush(self.dpy)

    def start_loop(self):
        t = threading.Thread(target=self._event_loop, daemon=True)
        t.start()

    def _get_win_class(self, dpy, win):
        atype = ctypes.c_ulong()
        aformat = ctypes.c_int()
        nitems = ctypes.c_ulong()
        after = ctypes.c_ulong()
        data = ctypes.c_void_p()
        rc = self.x11.XGetWindowProperty(
            dpy, win, self.A_WM_CLASS, 0, 128, 0, AnyPropertyType,
            ctypes.byref(atype), ctypes.byref(aformat),
            ctypes.byref(nitems), ctypes.byref(after), ctypes.byref(data),
        )
        if rc == 0 and data.value and nitems.value > 0:
            try:
                return ctypes.string_at(data.value, nitems.value).decode("utf-8", "replace").lower()
            finally:
                self.x11.XFree(data)
        elif data.value:
            self.x11.XFree(data)
        return ""

    def _check_new_clients(self):
        cur = set(self._get_prop_u32(self.dpy, self.root, self.A_CLIENT_LIST))
        added = cur - self.seen_clients
        self.seen_clients = cur
        for w in added:
            cls = self._get_win_class(self.dpy, w)
            if "chromium" in cls or "chrome" in cls:
                # Auto-snap newly launched Chromium browser onto the Top Screen (640x480)
                def _snap_later(win_id=w):
                    time.sleep(0.22)
                    if self._is_manageable_app(self.cmd_dpy, win_id):
                        self.snap_window("top", win_id)
                threading.Thread(target=_snap_later, daemon=True).start()

    def _event_loop(self):
        ev = XEvent()
        while True:
            self.x11.XNextEvent(self.dpy, ctypes.byref(ev))
            if ev.type == PropertyNotify:
                if ev.xproperty.atom == self.A_ACTIVE:
                    self._refresh_active()
                elif ev.xproperty.atom == self.A_CLIENT_LIST:
                    self._check_new_clients()
            elif ev.type == KeyPress:
                action = self.key_map.get(ev.xkey.keycode)
                if action:
                    GLib.idle_add(self.on_hotkey, action)

    def _send_wm_state(self, win, action_op, atom1, atom2=0):
        ev = XEvent()
        ev.xclient.type = ClientMessage
        ev.xclient.window = win
        ev.xclient.message_type = self.A_STATE
        ev.xclient.format = 32
        ev.xclient.data.l[0] = action_op  # 0=REMOVE, 1=ADD, 2=TOGGLE
        ev.xclient.data.l[1] = atom1
        ev.xclient.data.l[2] = atom2
        ev.xclient.data.l[3] = 2          # pager/user source
        ev.xclient.data.l[4] = 0
        self.x11.XSendEvent(
            self.cmd_dpy, self.root, 0,
            SubstructureRedirectMask | SubstructureNotifyMask, ctypes.byref(ev),
        )

    def _activate(self, win):
        ev = XEvent()
        ev.xclient.type = ClientMessage
        ev.xclient.window = win
        ev.xclient.message_type = self.A_ACTIVE
        ev.xclient.format = 32
        ev.xclient.data.l[0] = 2
        ev.xclient.data.l[1] = 0
        ev.xclient.data.l[2] = 0
        self.x11.XSendEvent(
            self.cmd_dpy, self.root, 0,
            SubstructureRedirectMask | SubstructureNotifyMask, ctypes.byref(ev),
        )

    def get_target_window(self):
        # Prefer currently active app window; fall back to last tracked app window
        vals = self._get_prop_u32(self.cmd_dpy, self.root, self.A_ACTIVE)
        if vals and self._is_manageable_app(self.cmd_dpy, vals[0]):
            self.last_app_win = vals[0]
            return vals[0]
        if self.last_app_win and self._is_manageable_app(self.cmd_dpy, self.last_app_win):
            return self.last_app_win
        # Last resort: top-most normal window from stacking list
        clients = self._get_prop_u32(self.cmd_dpy, self.root, self.A_CLIENTS)
        for w in reversed(clients):
            if self._is_manageable_app(self.cmd_dpy, w):
                self.last_app_win = w
                return w
        return 0

    def snap_window(self, mode, win=0):
        with self.lock:
            target = win or self.get_target_window()
            if not target:
                return
            split = is_split_mode()

            # 1. Remove fullscreen & maximized states cleanly
            self._send_wm_state(target, 0, self.A_FULL, 0)
            self._send_wm_state(target, 0, self.A_MAX_V, self.A_MAX_H)
            self.x11.XSync(self.cmd_dpy, 0)
            time.sleep(0.06)

            # 2. Move/resize into target screen rect (accounting for XP titlebar ~30px)
            if mode == "top":
                self.x11.XMoveResizeWindow(self.cmd_dpy, target, 4, 30, 632, 446)
                self.x11.XSync(self.cmd_dpy, 0)
                if split:
                    time.sleep(0.05)
                    self._send_wm_state(target, 1, self.A_MAX_V, self.A_MAX_H)
            elif mode == "bottom":
                self.x11.XMoveResizeWindow(self.cmd_dpy, target, 4, 510, 632, 416)
                self.x11.XSync(self.cmd_dpy, 0)
                if split:
                    time.sleep(0.05)
                    self._send_wm_state(target, 1, self.A_MAX_V, self.A_MAX_H)
            elif mode == "both":
                self.x11.XMoveResizeWindow(self.cmd_dpy, target, 4, 30, 632, 896)
                self.x11.XSync(self.cmd_dpy, 0)
                if not split:
                    time.sleep(0.05)
                    self._send_wm_state(target, 1, self.A_MAX_V, self.A_MAX_H)

            self._activate(target)
            self.x11.XRaiseWindow(self.cmd_dpy, target)
            self.x11.XSync(self.cmd_dpy, 0)

    def swap_screens(self):
        clients = self._get_prop_u32(self.cmd_dpy, self.root, self.A_CLIENTS)
        top_win = 0
        bot_win = 0
        for w in reversed(clients):
            if not self._is_manageable_app(self.cmd_dpy, w):
                continue
            g = self._win_geom(self.cmd_dpy, w)
            if not g:
                continue
            cy = g[1] + g[3] // 2
            if cy < 480 and not top_win:
                top_win = w
            elif cy >= 480 and not bot_win:
                bot_win = w
            if top_win and bot_win:
                break
        if top_win and bot_win:
            self.snap_window("bottom", top_win)
            self.snap_window("top", bot_win)
        elif top_win:
            self.snap_window("bottom", top_win)
        elif bot_win:
            self.snap_window("top", bot_win)


# ---------------------------------------------------------------------------
# System Actions (Display Mode, OSK, Xbox Pad Toggle)
# ---------------------------------------------------------------------------

def is_split_mode():
    try:
        out = subprocess.check_output(["xrandr", "--listmonitors"], text=True, stderr=subprocess.DEVNULL)
        return "RGDS" not in out
    except Exception:
        return True


def set_display_mode(mode):
    os.makedirs(os.path.dirname(MODE_PREF_FILE), exist_ok=True)
    with open(MODE_PREF_FILE, "w") as f:
        f.write(mode + "\n")
    if mode == "split":
        subprocess.run(["xrandr", "--delmonitor", "RGDS"], stderr=subprocess.DEVNULL, check=False)
    else:
        subprocess.run(
            ["xrandr", "--setmonitor", "RGDS", "640/80x960/120+0+0", "DSI-2,DSI-1"],
            stderr=subprocess.DEVNULL, check=False,
        )
    subprocess.run(["/usr/local/bin/rgds-map-touch.sh"], stderr=subprocess.DEVNULL, check=False)


def is_xbox_mode():
    try:
        return open(XBOX_MODE_FILE).read().strip().lower() == "xbox"
    except Exception:
        return False


def toggle_xbox_mode():
    nxt = "desktop" if is_xbox_mode() else "xbox"
    try:
        with open(XBOX_MODE_FILE, "w") as f:
            f.write(nxt + "\n")
    except Exception:
        pass


def is_mouse_mode():
    try:
        return open(MOUSE_MODE_FILE).read().strip().lower() == "on"
    except Exception:
        return False


def toggle_mouse_mode():
    nxt = "off" if is_mouse_mode() else "on"
    try:
        with open(MOUSE_MODE_FILE, "w") as f:
            f.write(nxt + "\n")
    except Exception:
        pass


def launch_osk(*extra_args):
    subprocess.Popen(
        [OSK_BIN, *extra_args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


# ---------------------------------------------------------------------------
# StatusNotifierItem D-Bus Tray Icons (native XP taskbar notification area!)
# ---------------------------------------------------------------------------

class TrayItem:
    def __init__(self, bus, item_path, menu_path, item_id, title, tooltip, icon_bytes, is_menu, on_activate, menu_builder, on_menu_click):
        self.bus = bus
        self.item_path = item_path
        self.menu_path = menu_path
        self.on_activate = on_activate
        self.menu_builder = menu_builder
        self.on_menu_click = on_menu_click
        self.props = {
            "Id": GLib.Variant("s", item_id),
            "Title": GLib.Variant("s", title),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", ""),
            "IconThemePath": GLib.Variant("s", ""),
            "IconPixmap": GLib.Variant("a(iiay)", [(16, 16, icon_bytes)]),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], title, tooltip)),
            "ItemIsMenu": GLib.Variant("b", is_menu),
            "Menu": GLib.Variant("o", menu_path),
        }
        node = Gio.DBusNodeInfo.new_for_xml(ITEM_XML)
        bus.register_object(item_path, node.interfaces[0], self._on_item_method, self._on_prop, None)
        bus.register_object(menu_path, node.interfaces[1], self._on_menu_method, None, None)

    def register(self):
        try:
            self.bus.call_sync(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher",
                "org.kde.StatusNotifierWatcher",
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (self.item_path,)),
                None, Gio.DBusCallFlags.NONE, 2000, None,
            )
            return True
        except Exception:
            return False

    def _on_prop(self, bus, sender, path, iface, name):
        return self.props[name]

    def _on_item_method(self, bus, sender, path, iface, name, params, invocation):
        if name == "Activate" and self.on_activate:
            GLib.idle_add(self.on_activate)
        invocation.return_value(None)

    def _on_menu_method(self, bus, sender, path, iface, name, params, invocation):
        if name == "GetLayout":
            entries = self.menu_builder()
            children = [GLib.Variant("(ia{sv}av)", e) for e in entries]
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (1, (0, {}, children))))
        elif name == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (True,)))
        elif name == "Event":
            item_id, ev_type, _data, _ts = params.unpack()
            if ev_type == "clicked" and self.on_menu_click:
                GLib.idle_add(self.on_menu_click, item_id)
            invocation.return_value(None)
        else:
            invocation.return_value(None)


def mi(item_id, label, check=None, radio=None):
    props = {"label": GLib.Variant("s", label)}
    if check is not None:
        props["toggle-type"] = GLib.Variant("s", "checkmark")
        props["toggle-state"] = GLib.Variant("i", 1 if check else 0)
    elif radio is not None:
        props["toggle-type"] = GLib.Variant("s", "radio")
        props["toggle-state"] = GLib.Variant("i", 1 if radio else 0)
    return (item_id, props, [])


def msep(item_id):
    return (item_id, {"type": GLib.Variant("s", "separator")}, [])


def main():
    # Single instance per user session
    rt = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/rgds-tray-{os.getuid()}"
    os.makedirs(rt, exist_ok=True)
    pf = os.path.join(rt, "rgds-tray.pid")
    try:
        old = int(open(pf).read().strip())
        if old != os.getpid():
            os.kill(old, signal.SIGTERM)
            time.sleep(0.15)
    except Exception:
        pass
    with open(pf, "w") as f:
        f.write(f"{os.getpid()}\n")

    def on_hotkey(action):
        if action == "toggle_osk":
            launch_osk("--toggle")
        elif action == "snap_top":
            xctl.snap_window("top")
        elif action == "snap_bottom":
            xctl.snap_window("bottom")
        elif action == "snap_both":
            xctl.snap_window("both")
        return False

    xctl = X11Controller(on_hotkey)
    xctl.start_loop()

    bus = None
    for _ in range(40):
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            break
        except Exception:
            time.sleep(0.5)
    if not bus:
        sys.exit(1)

    def osk_from_tray(*args):
        # A tap on the tray left the keyboard focus on XP's taskbar, where what
        # the on-screen keyboard types would be lost: give it back to the window.
        with xctl.lock:
            win = xctl.get_target_window()
            launch_osk(*args)
            if win:
                xctl._activate(win)
                xctl.x11.XFlush(xctl.cmd_dpy)
        return False

    def osk_menu():
        return [
            mi(1, "Show / Hide Keyboard (L2)"),
            msep(2),
            mi(3, "Keyboard on Bottom Screen"),
            mi(4, "Keyboard on Top Screen"),
            mi(5, "Keyboard + Trackpad"),
        ]

    def on_osk_click(mid):
        if mid == 1:
            osk_from_tray("--toggle")
        elif mid == 3:
            osk_from_tray()
        elif mid == 4:
            osk_from_tray("--top")
        elif mid == 5:
            osk_from_tray("--pad")
        return False

    def screen_menu():
        split = is_split_mode()
        xbox = is_xbox_mode()
        mouse = is_mouse_mode()
        return [
            mi(1, "Send Window -> Top Screen (L1)"),
            mi(2, "Send Window -> Bottom Screen (R1)"),
            mi(3, "Span Window -> Both Screens (R2)"),
            mi(4, "Swap Top <-> Bottom Windows"),
            msep(5),
            mi(6, "Split Dual Screens (2x 640x480)", radio=split),
            mi(7, "Unified Tall Screen (1x 640x960)", radio=not split),
            msep(8),
            mi(10, "Joystick Mouse Mode (Select)", check=mouse),
            mi(9, "Xbox Controller Mode (Select+Home)", check=xbox),
        ]

    def on_screen_click(mid):
        if mid == 1:
            xctl.snap_window("top")
        elif mid == 2:
            xctl.snap_window("bottom")
        elif mid == 3:
            xctl.snap_window("both")
        elif mid == 4:
            xctl.swap_screens()
        elif mid == 6:
            set_display_mode("split")
        elif mid == 7:
            set_display_mode("unified")
        elif mid == 9:
            toggle_xbox_mode()
        elif mid == 10:
            toggle_mouse_mode()
        return False

    osk_item = TrayItem(
        bus, "/RgdsOskItem", "/RgdsOskMenu",
        "rgds-osk", "Touch Keyboard (L2)", "Tap to toggle on-screen keyboard",
        KB_ICON, False, lambda: osk_from_tray("--toggle"), osk_menu, on_osk_click,
    )
    screen_item = TrayItem(
        bus, "/RgdsScreenItem", "/RgdsScreenMenu",
        "rgds-displays", "RG DS Dual-Screen Control", "Pick screen for active app or switch display mode",
        SCREEN_ICON, True, None, screen_menu, on_screen_click,
    )

    registered = [False, False]

    def ensure_registered():
        if not registered[0]:
            registered[0] = osk_item.register()
        if not registered[1]:
            registered[1] = screen_item.register()
        return not (registered[0] and registered[1])

    # Re-register automatically whenever StatusNotifierWatcher (bridge/tray) restarts
    def on_watcher_appeared(conn, name, owner):
        registered[0] = osk_item.register()
        registered[1] = screen_item.register()

    Gio.bus_watch_name_on_connection(
        bus, "org.kde.StatusNotifierWatcher", Gio.BusNameWatcherFlags.NONE,
        on_watcher_appeared, None,
    )
    if ensure_registered():
        GLib.timeout_add_seconds(1, ensure_registered)

    loop = GLib.MainLoop()
    signal.signal(signal.SIGTERM, lambda *_: loop.quit())
    signal.signal(signal.SIGINT, lambda *_: loop.quit())
    loop.run()


if __name__ == "__main__":
    main()
