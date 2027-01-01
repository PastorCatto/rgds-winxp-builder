#!/usr/bin/env python3
"""The lock screen of the XP Wayland session on the RG DS: LightDM's logon
screen (X11, with the on-screen keyboard) over the running session, which keeps
everything open and comes back when the password is typed there.

win4wine's supervisor runs it as its lock screen (patches/*/0010) and
talks to it as to greeter/xp-lock.c (session/screen.c):
  in:   lock / start    lock now        unlock   logind says the user is back
  out:  locked          the logon screen covers the session
  exit: 0 unlocked, 2 it cannot lock on this machine
"""
import os
import select
import subprocess
import sys
import time


def active():
    """Whether this session is the one on the screens."""
    session = os.environ.get("XDG_SESSION_ID", "")
    out = subprocess.run(["loginctl", "show-session", session, "-p", "Active", "--value"],
                         capture_output=True, text=True, timeout=10)
    return out.stdout.strip() != "no"


def read_line(timeout):
    """A line from the supervisor, None when there is none in time."""
    global pending
    if b"\n" not in pending:
        if not select.select([0], [], [], timeout)[0]:
            return None
        chunk = os.read(0, 256)
        if not chunk:
            sys.exit(0)             # the supervisor is gone
        pending += chunk
    if b"\n" not in pending:
        return None
    line, pending = pending.split(b"\n", 1)
    return line.decode(errors="replace").split()


def show_logon_screen():
    try:
        if subprocess.run(["dm-tool", "lock"], timeout=15).returncode != 0:
            return False
    except (OSError, subprocess.TimeoutExpired) as ex:
        print(f"rgds-lock: dm-tool: {ex}", file=sys.stderr, flush=True)
        return False
    deadline = time.monotonic() + 15
    while active():
        if time.monotonic() > deadline:
            print("rgds-lock: the logon screen did not come up", file=sys.stderr, flush=True)
            return False
        time.sleep(0.2)
    return True


def screens_on():
    """Both screens on again once the session shows (the logon screen or a
    suspend may have left them off)."""
    deadline = time.monotonic() + 5
    while not active() and time.monotonic() < deadline:
        time.sleep(0.2)
    time.sleep(1)
    try:
        subprocess.run(["wlopm", "--on", "*"], timeout=10)
    except (OSError, subprocess.TimeoutExpired) as ex:
        print(f"rgds-lock: wlopm: {ex}", file=sys.stderr, flush=True)


pending = b""


def main():
    if "--standby" in sys.argv:
        while True:
            words = read_line(None)
            if words and words[0] in ("lock", "start"):
                break
    if not show_logon_screen():
        return 2
    print("locked", flush=True)
    back = None                     # since when the session shows again
    while True:
        words = read_line(0.5)
        if words and words[0] == "unlock":
            screens_on()
            return 0
        if words and words[0] == "lock":
            print("locked", flush=True)
        if not active():
            back = None
        elif back is None:
            back = time.monotonic()
        elif time.monotonic() - back > 3:
            # Shown again without the password (a keyboard's Ctrl+Alt+F7):
            # lock again.
            if not show_logon_screen():
                return 2
            back = None


sys.exit(main())
