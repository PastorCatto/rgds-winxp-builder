#!/usr/bin/env python3
"""XP's "Updates are ready for your computer": a yellow shield by the clock.

Started now and then by rgds-update-notify.timer (a systemd user timer). It
ends at once unless the XP session is running and apt has updates waiting, so
it uses no memory the rest of the time. Otherwise it shows the shield and one
balloon, opens Windows Update when either is clicked, and goes when nothing is
left to update or the session ends.

The package lists themselves are refreshed by apt's own daily timer
(/etc/apt/apt.conf.d/20rgds-updates).
"""
import os
import re
import subprocess
import sys

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

WINDOW = os.path.join(os.path.dirname(os.path.realpath(__file__)), "rgds-windows-update.py")
WATCHED = ("/var/lib/dpkg/status", "/var/lib/apt/lists")
SESSION_KEYS = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR")
TITLE = "Updates are ready for your computer"
BODY = "Click here to choose and install them."
WATCHER = "org.kde.StatusNotifierWatcher"

ITEM_XML = """<node>
<interface name="org.kde.StatusNotifierItem">
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="IconPixmap" type="a(iiay)" access="read"/>
  <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
</interface>
</node>"""

# A yellow security shield with an exclamation mark, drawn for this project.
SHIELD = [
    "................",
    "..DDDDDDDDDDDD..",
    "..DLLLLLLLYYYD..",
    "..DLLLLKKLYYYD..",
    "..DLLLLKKYYYYD..",
    "..DLLLLKKYYYYD..",
    "..DLLLLKKYYYYD..",
    "..DLLLLKKYYYYD..",
    "..DLLLLLYYYYYD..",
    "...DLLLKKYYYD...",
    "...DLLLKKYYYD...",
    "....DLLYYYYD....",
    ".....DLYYYD.....",
    "......DYYD......",
    ".......DD.......",
    "................",
]
PALETTE = {"D": (255, 128, 92, 0), "L": (255, 255, 224, 96), "Y": (255, 240, 184, 0), "K": (255, 40, 28, 0)}


def icon_bytes():
    """16x16 ARGB32 in network byte order, as StatusNotifierItem takes it."""
    return b"".join(bytes(PALETTE.get(c, (0, 0, 0, 0))) for row in SHIELD for c in row)


def session_environment():
    """The display variables of this user's running XP session, or None: a
    systemd user service is not told them."""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat(f"/proc/{pid}").st_uid != os.getuid():
                continue
            with open(f"/proc/{pid}/cmdline", "rb") as file:
                if not file.read().split(b"\0")[0].endswith(b"/bridge/supervisor"):
                    continue
            with open(f"/proc/{pid}/environ", "rb") as file:
                pairs = dict(item.split(b"=", 1) for item in file.read().split(b"\0") if b"=" in item)
        except OSError:
            continue
        found = {key: os.fsdecode(pairs[key.encode()]) for key in SESSION_KEYS if key.encode() in pairs}
        if "DISPLAY" in found:
            return found
    return None


def waiting():
    """How many installed packages have a newer version: the same question
    rgds-update-helper asks, which needs no privileges."""
    result = subprocess.run(["apt-get", "-s", "upgrade", "--with-new-pkgs"], capture_output=True, text=True,
                            env=dict(os.environ, LC_ALL="C.UTF-8"), check=False)
    if result.returncode:
        return None    # apt is busy or broken: no news either way
    return len(re.findall(r"^Inst \S+ \[", result.stdout, re.MULTILINE))


class Notifier:
    def __init__(self, environment):
        self.environment = environment
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.window = None
        self.notification = 0
        self.recheck_source = 0
        self.seen_watcher = False
        self.properties = {
            "Id": GLib.Variant("s", "rgds-windows-update"),
            "Title": GLib.Variant("s", "Windows Update"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", ""),
            "IconPixmap": GLib.Variant("a(iiay)", [(16, 16, icon_bytes())]),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], TITLE, "")),
            "ItemIsMenu": GLib.Variant("b", False),
        }
        interface = Gio.DBusNodeInfo.new_for_xml(ITEM_XML).interfaces[0]
        self.bus.register_object("/StatusNotifierItem", interface, self.on_method, self.on_property, None)
        Gio.bus_watch_name_on_connection(self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE,
                                         self.on_watcher, self.on_watcher_gone)
        self.bus.signal_subscribe(None, "org.freedesktop.Notifications", "ActionInvoked",
                                  "/org/freedesktop/Notifications", None, Gio.DBusSignalFlags.NONE, self.on_action)
        self.monitors = []
        for path in WATCHED:
            monitor = Gio.File.new_for_path(path).monitor(Gio.FileMonitorFlags.NONE, None)
            monitor.connect("changed", lambda *_: self.recheck_later())
            self.monitors.append(monitor)
        # The tray bridge may still be starting; without it there is nowhere to show.
        GLib.timeout_add_seconds(120, self.give_up)

    def give_up(self):
        if not self.seen_watcher:
            self.loop.quit()
        return GLib.SOURCE_REMOVE

    def on_watcher(self, *_):
        self.seen_watcher = True
        try:
            self.bus.call_sync(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                               GLib.Variant("(s)", ("/StatusNotifierItem",)), None, Gio.DBusCallFlags.NONE,
                               5000, None)
        except GLib.Error as error:
            print(f"no tray icon: {error.message}", file=sys.stderr)
            return
        # Once the icon is there, the balloon comes out of it (same process).
        if not self.notification:
            GLib.timeout_add_seconds(3, self.balloon)

    def on_watcher_gone(self, *_):
        if self.seen_watcher:    # the session has ended
            self.loop.quit()

    def balloon(self):
        if self.notification:
            return GLib.SOURCE_REMOVE
        try:
            reply = self.bus.call_sync(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                "Notify", GLib.Variant("(susssasa{sv}i)", ("Windows Update", 0, "", TITLE, BODY,
                                                           ["default", "Install updates"], {}, 20000)),
                GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
            self.notification = reply.unpack()[0]
        except GLib.Error as error:    # the icon alone will do
            print(f"no balloon: {error.message}", file=sys.stderr)
        return GLib.SOURCE_REMOVE

    def open_window(self):
        if self.window is None or self.window.poll() is not None:
            self.window = subprocess.Popen([sys.executable, WINDOW], env=dict(os.environ, **self.environment),
                                           start_new_session=True)

    def on_action(self, _bus, _sender, _path, _interface, _signal, parameters, *_):
        if parameters.unpack()[0] == self.notification:
            self.open_window()

    def on_method(self, _bus, _sender, _path, _interface, _method, _parameters, invocation):
        self.open_window()    # a click of any kind: there is no menu
        invocation.return_value(None)

    def on_property(self, _bus, _sender, _path, _interface, name):
        return self.properties[name]

    def recheck_later(self):
        if self.recheck_source:
            GLib.source_remove(self.recheck_source)
        self.recheck_source = GLib.timeout_add_seconds(30, self.recheck)

    def recheck(self):
        self.recheck_source = 0
        if waiting() == 0:
            self.loop.quit()
        return GLib.SOURCE_REMOVE


def main():
    environment = session_environment()
    if not environment or not waiting():
        return
    Notifier(environment).loop.run()


if __name__ == "__main__":
    main()
