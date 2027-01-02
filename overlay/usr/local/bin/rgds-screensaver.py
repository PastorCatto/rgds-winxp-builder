#!/usr/bin/env python3
"""XP's screen saver in the Wayland session.

The shell starts screen savers only under X11, so rgds-screen-timeout.sh starts
them through this, with what was chosen in Display Properties.

    rgds-screensaver.py settings    prints "SECONDS SECURE" if one is chosen
    rgds-screensaver.py run         shows it until it ends or this is stopped
"""
import ctypes
import glob
import os
import signal
import subprocess
import sys
import time

WINE = os.path.expanduser("~/win4wine/.local/wine-box64/bin/wine")
# what ties a process to the Wine process it was read from
NOT_INHERITED = ("WINELOADERNOEXEC", "WINESERVERSOCKET", "WINEPRELOADRESERVE")


def session_env():
    """The environment of the shell's own Windows programs, or None."""
    for proc in glob.glob("/proc/[0-9]*"):
        try:
            if os.stat(proc).st_uid != os.getuid():
                continue
            with open(proc + "/cmdline", "rb") as f:
                if b"explorer.exe" not in f.read():
                    continue
            with open(proc + "/environ", "rb") as f:
                text = f.read().decode(errors="surrogateescape")
        except OSError:
            continue
        env = dict(v.split("=", 1) for v in text.split("\0") if "=" in v)
        if "WINEPREFIX" in env:
            for name in NOT_INHERITED:
                env.pop(name, None)
            env.setdefault("DISPLAY", ":0")
            return env
    return None


def chosen(prefix):
    """(program, seconds to wait, password on resume), or None for "(None)"."""
    values, inside = {}, False
    try:
        with open(os.path.join(prefix, "user.reg"), encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\n")
                if line.startswith("["):
                    inside = line.lower().startswith("[control panel\\\\desktop]")
                elif inside and line.startswith('"') and '"="' in line:
                    name, value = line[1:-1].split('"="', 1)
                    values[name.lower()] = value.replace("\\\\", "\\")
    except OSError:
        return None
    program = values.get("scrnsave.exe", "").strip()
    wait = values.get("screensavetimeout", "600")
    wait = int(wait) if wait.isdigit() else 600
    if not program or program.lower() == "(none)" or values.get("screensaveactive") == "0" or not wait:
        return None
    return program, wait, values.get("screensaverissecure") == "1"


def windows_path(prefix, program):
    """XP's 32-bit savers are in syswow64, whichever directory was recorded."""
    name = program.rsplit("\\", 1)[-1].lower()
    try:
        for found in os.listdir(os.path.join(prefix, "drive_c/windows/syswow64")):
            if found.lower() == name:
                return "C:\\windows\\syswow64\\" + found
    except OSError:
        pass
    return program


def xdotool(env, *args):
    try:
        return subprocess.run(["xdotool", *args], env=env, capture_output=True, text=True,
                              timeout=5).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return []


def screen_size(env):
    """Both screens together (xdotool's getdisplaygeometry gives only one)."""
    x = ctypes.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    for name in ("XDisplayWidth", "XDisplayHeight"):
        getattr(x, name).argtypes = [ctypes.c_void_p, ctypes.c_int]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x.XOpenDisplay(env["DISPLAY"].encode())
    if not display:
        return None
    size = x.XDisplayWidth(display, 0), x.XDisplayHeight(display, 0)
    x.XCloseDisplay(display)
    return size


def move_to_top(env, window):
    """Take a window out of full screen and put it at 0,0.

    It asks for both screens, but the compositor starts a full-screen window on
    the bottom one, which leaves the top screen showing the desktop.  (The
    window stays an ordinary one: the XP logo, a second window, stays above.)
    """
    x = ctypes.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
    x.XMoveWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int]
    x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]

    class ClientMessage(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                    ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong),
                    ("format", ctypes.c_int), ("data", ctypes.c_long * 5)]

    class Event(ctypes.Union):
        _fields_ = [("message", ClientMessage), ("pad", ctypes.c_long * 24)]

    display = x.XOpenDisplay(env["DISPLAY"].encode())
    if not display:
        return
    event = Event()
    m = event.message
    m.type, m.window, m.format = 33, window, 32        # ClientMessage
    m.message_type = x.XInternAtom(display, b"_NET_WM_STATE", 0)
    m.data[0] = 0                                       # remove
    m.data[1] = x.XInternAtom(display, b"_NET_WM_STATE_FULLSCREEN", 0)
    m.data[3] = 2                                       # asked by a pager
    # SubstructureRedirectMask | SubstructureNotifyMask
    x.XSendEvent(display, x.XDefaultRootWindow(display), 0, 1 << 20 | 1 << 19, ctypes.byref(event))
    x.XSync(display, 0)
    time.sleep(0.4)
    x.XMoveWindow(display, window, 0, 0)
    x.XSync(display, 0)
    x.XCloseDisplay(display)


def cover(env, process):
    """Wait for the saver's screen-sized window and move it over both screens."""
    screen = screen_size(env)
    if not screen:
        return
    size = {f"WIDTH={screen[0]}", f"HEIGHT={screen[1]}"}
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and process.poll() is None:
        time.sleep(0.25)
        for window in xdotool(env, "search", "--onlyvisible", "--classname", r"\.scr$"):
            if size <= set(xdotool(env, "getwindowgeometry", "--shell", window)):
                time.sleep(0.5)
                move_to_top(env, int(window))
                return


def run(env, program):
    def stop(number, frame):
        raise SystemExit

    signal.signal(signal.SIGTERM, stop)
    process = subprocess.Popen([WINE, windows_path(env["WINEPREFIX"], program), "/s"], env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        cover(env, process)
        process.wait()
    finally:
        for number in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, number)
                process.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass


def main():
    env = session_env()
    saver = env and chosen(env["WINEPREFIX"])
    if not saver:
        return 1
    program, wait, secure = saver
    if sys.argv[1:] == ["settings"]:
        print(wait, int(secure))
    elif sys.argv[1:] == ["run"]:
        run(env, program)
    else:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
