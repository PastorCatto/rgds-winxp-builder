#!/usr/bin/env python3
"""
Anbernic RG DS — Authentic Windows Boot Manager (BOOTMGR) OS Picker.

Runs right before LightDM (rgds-bootmgr.service) when 2+ Win4Wine shells are
installed (e.g., Windows 7 + Earlier Version of Windows / Windows XP).
- Top 640x480 screen: Pixel-authentic Windows Boot Manager (black background,
  silver header/footer bars, inverted selection bar, live countdown, D-Pad +
  A/Enter + direct tap support).
- Bottom 640x480 screen: Subtle dark touch controls (Up, Down, Start OS, Pause).
- Syncs directly with upstream Win4Wine's /etc/win4wine/login-session, LightDM
  user-session, AccountsService, ~/.dmrc, and plays a brief matching boot
  transition ("Starting Windows" glowing 4-color orb for Win7, or classic XP
  Professional logo + progress bar for XP) before handing off to LightDM!
"""
import glob
import importlib.util
import math
import os
import re
import subprocess
import sys
import time
from PIL import Image, ImageDraw, ImageFont

_spec = importlib.util.spec_from_file_location("rgds_ui_common", "/usr/local/sbin/rgds-ui-common.py")
ui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui)

XSESSIONS = "/usr/share/xsessions"
LOGIN_SESSION_FILE = "/etc/win4wine/login-session"
LIGHTDM_CONF = "/etc/lightdm/lightdm.conf.d/95-xp-greeter.conf"
XP_ASSETS = "/var/lib/rgds-setup/assets"
BOOT_COUNTDOWN = 6

# Colors — authentic Windows Vista/7 BOOTMGR VGA palette
BG = (0, 0, 0)
BAR_BG = (192, 192, 192)
BAR_FG = (0, 0, 0)
TXT_NORM = (192, 192, 192)
TXT_DIM = (128, 128, 128)
TXT_BRIGHT = (255, 255, 255)
SEL_BG = (192, 192, 192)
SEL_FG = (0, 0, 0)


def load_mono(size):
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    ):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def load_mono_bold(size):
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return load_mono(size)


def detect_shells():
    """Return installed Win4Wine X11 shells in authentic Windows Boot Manager order."""
    has_win7 = os.path.exists(os.path.join(XSESSIONS, "windows7-shell.desktop"))
    candidates = [
        ("windows7-shell", "Windows 7", "win7"),
        (
            "xp-shell",
            "Earlier Version of Windows (Windows XP)" if has_win7 else "Microsoft Windows XP Professional",
            "xp",
        ),
        ("win2k-shell", "Microsoft Windows 2000 Professional", "win2k"),
        ("reactos-shell", "ReactOS", "reactos"),
    ]
    found = []
    for sess, label, key in candidates:
        if os.path.exists(os.path.join(XSESSIONS, f"{sess}.desktop")):
            found.append({"session": sess, "label": label, "key": key, "tool": False})
    return found


def current_default_session():
    try:
        s = open(LOGIN_SESSION_FILE).read().strip()
        if s:
            return s
    except OSError:
        pass
    try:
        txt = open(LIGHTDM_CONF).read()
        m = re.search(r"^user-session=(.+)$", txt, re.MULTILINE)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return "windows7-shell"


def apply_session_choice(session_name):
    """Apply chosen session across Win4Wine login-session, LightDM, AccountsService, and ~/.dmrc."""
    os.makedirs(os.path.dirname(LOGIN_SESSION_FILE), exist_ok=True)
    with open(LOGIN_SESSION_FILE, "w") as f:
        f.write(session_name + "\n")

    if os.path.exists(LIGHTDM_CONF):
        txt = open(LIGHTDM_CONF).read()
        if re.search(r"^user-session=", txt, re.MULTILINE):
            txt = re.sub(r"^user-session=.*$", f"user-session={session_name}", txt, flags=re.MULTILINE)
        else:
            txt += f"\nuser-session={session_name}\n"
        # Switch greeter to match chosen Windows shell when installed
        greeter_map = {
            "windows7-shell": "win7-greeter",
            "xp-shell": "xp-greeter",
            "win2k-shell": "win2k-greeter",
            "reactos-shell": "reactos-greeter",
        }
        want_g = greeter_map.get(session_name, "xp-greeter")
        if os.path.exists(f"/usr/share/xgreeters/{want_g}.desktop"):
            if re.search(r"^greeter-session=", txt, re.MULTILINE):
                txt = re.sub(r"^greeter-session=.*$", f"greeter-session={want_g}", txt, flags=re.MULTILINE)
        open(LIGHTDM_CONF, "w").write(txt)

    # Update ~/.dmrc and AccountsService for any normal user (UID >= 1000)
    try:
        for line in open("/etc/passwd"):
            parts = line.strip().split(":")
            if len(parts) < 6:
                continue
            user, uid, home = parts[0], int(parts[2]), parts[5]
            if uid < 1000 or uid >= 60000 or not os.path.isdir(home):
                continue
            dmrc = os.path.join(home, ".dmrc")
            with open(dmrc, "w") as f:
                f.write(f"[Desktop]\nSession={session_name}\n")
            subprocess.run(["chown", f"{uid}:{uid}", dmrc], check=False)
            acct = f"/var/lib/AccountsService/users/{user}"
            if os.path.exists(acct):
                atxt = open(acct).read()
                if re.search(r"^XSession=", atxt, re.MULTILINE):
                    atxt = re.sub(r"^XSession=.*$", f"XSession={session_name}", atxt, flags=re.MULTILINE)
                elif re.search(r"^Session=", atxt, re.MULTILINE):
                    atxt = re.sub(r"^Session=.*$", f"Session={session_name}", atxt, flags=re.MULTILINE)
                else:
                    atxt += f"\nXSession={session_name}\n"
                open(acct, "w").write(atxt)
    except Exception:
        pass


def play_boot_transition(win, key):
    """Brief authentic boot splash transition matching the chosen Windows edition."""
    f_big = load_mono(22)
    f_sm = load_mono(12)
    if key == "win7":
        # Authentic Windows 7 "Starting Windows" glowing 4-color orb animation
        colors = [
            (242, 80, 34),   # Red
            (127, 186, 0),   # Green
            (0, 164, 239),   # Blue
            (255, 185, 0),   # Yellow
        ]
        for step in range(28):
            t = step / 27.0
            top = Image.new("RGB", (640, 480), (0, 0, 0))
            bot = Image.new("RGB", (640, 480), (0, 0, 0))
            dt = ImageDraw.Draw(top)
            cx, cy = 320, 190
            # Swirling glowing orbs converging into the 4-pane Windows 7 flag
            converge = max(0.0, 1.0 - t * 1.45)
            glow = int(min(1.0, t * 2.2) * 255)
            offsets = [(-22, -20), (22, -20), (-22, 20), (22, 20)]
            for idx, ((ox, oy), col) in enumerate(zip(offsets, colors)):
                ang = (1.0 - t) * 4.5 + idx * (math.pi / 2.0)
                px = int(cx + ox * (1.0 - converge * 0.3) + math.cos(ang) * 70 * converge)
                py = int(cy + oy * (1.0 - converge * 0.3) + math.sin(ang) * 70 * converge)
                r_outer = 24 if converge < 0.2 else 18
                # Soft halo
                c_dim = tuple(int(c * glow / 600) for c in col)
                c_mid = tuple(int(c * glow / 320) for c in col)
                c_hi = tuple(int(min(255, c * glow / 230)) for c in col)
                dt.ellipse((px - r_outer, py - r_outer, px + r_outer, py + r_outer), fill=c_dim)
                dt.ellipse((px - 15, py - 15, px + 15, py + 15), fill=c_mid)
                dt.rounded_rectangle((px - 12, py - 11, px + 12, py + 11), radius=4, fill=c_hi)
            fade_txt = int(min(1.0, t * 1.8) * 235)
            dt.text((216, 286), "Starting Windows", font=f_big, fill=(fade_txt, fade_txt, fade_txt))
            dt.text((196, 444), "© Microsoft Corporation", font=f_sm, fill=(fade_txt // 2, fade_txt // 2, fade_txt // 2))
            win.blit_pair(top, bot)
            time.sleep(0.055)
    elif key == "xp":
        # Classic Windows XP Professional boot splash using user's ISO assets if present
        bg_path = os.path.join(XP_ASSETS, "boot", "xp_boot_bg.png")
        bar_path = os.path.join(XP_ASSETS, "boot", "xp_boot_bar.png")
        bg_img = Image.open(bg_path).convert("RGB").resize((640, 480)) if os.path.exists(bg_path) else None
        bar_img = Image.open(bar_path).convert("RGB") if os.path.exists(bar_path) else None
        bot = Image.new("RGB", (640, 480), (0, 0, 0))
        for step in range(22):
            top = bg_img.copy() if bg_img else Image.new("RGB", (640, 480), (0, 0, 0))
            dt = ImageDraw.Draw(top)
            if not bg_img:
                dt.text((185, 200), "Windows XP Professional", font=f_big, fill=(235, 235, 235))
            bx = 235 + (step % 20) * 8
            for k in range(3):
                cx = bx + k * 8
                if 259 <= cx <= 377:
                    if bar_img:
                        top.paste(bar_img, (cx, 354))
                    else:
                        dt.rectangle((cx, 354, cx + 6, 366), fill=(68, 128, 245))
            win.blit_pair(top, bot)
            time.sleep(0.075)


def main():
    force_show = "--force" in sys.argv
    shells = detect_shells()
    if len(shells) < 2 and not force_show:
        sys.exit(0)

    items = list(shells)
    tools = [{"session": "__recovery__", "label": "RG DS System Recovery / eMMC Backup", "key": "recovery", "tool": True}]
    all_items = items + tools

    def_sess = current_default_session()
    sel = 0
    for idx, it in enumerate(items):
        if it["session"] == def_sess:
            sel = idx
            break

    win = ui.DualScreenWindow("Windows Boot Manager")
    f_hdr = load_mono_bold(15)
    f_body = load_mono(13)
    f_item = load_mono_bold(14)
    f_btn = load_mono_bold(15)
    f_sm = load_mono(12)

    countdown = float(BOOT_COUNTDOWN)
    paused = False
    last_tick = time.monotonic()
    last_sec_drawn = -1
    dirty = True

    item_rects = []
    # Bottom screen touch buttons
    BTN_UP = (40, 70, 290, 170)
    BTN_DN = (40, 195, 290, 295)
    BTN_GO = (325, 70, 600, 295)
    BTN_PAUSE = (40, 325, 600, 415)

    def render():
        nonlocal item_rects, last_sec_drawn
        top = Image.new("RGB", (640, 480), BG)
        bot = Image.new("RGB", (640, 480), (10, 12, 16))
        dt = ImageDraw.Draw(top)
        db = ImageDraw.Draw(bot)

        # Authentic Windows Boot Manager silver top bar
        dt.rectangle((0, 0, 639, 26), fill=BAR_BG)
        dt.text((228, 5), "Windows Boot Manager", font=f_hdr, fill=BAR_FG)

        dt.text((22, 46), "Choose an operating system to start, or tap a choice:", font=f_body, fill=TXT_NORM)
        dt.text((22, 66), "(Use the D-Pad to highlight your choice, then press A/ENTER.)", font=f_body, fill=TXT_NORM)

        item_rects = []
        y = 104
        for idx, it in enumerate(items):
            r = (22, y, 618, y + 32)
            item_rects.append((r, idx))
            if idx == sel:
                dt.rectangle(r, fill=SEL_BG)
                dt.text((34, y + 7), it["label"], font=f_item, fill=SEL_FG)
            else:
                dt.text((34, y + 7), it["label"], font=f_item, fill=TXT_NORM)
            y += 38

        dt.text((22, y + 18), "To specify an advanced option for this choice, press X/F8.", font=f_sm, fill=TXT_DIM)

        sec = max(0, int(math.ceil(countdown)))
        last_sec_drawn = sec
        if paused:
            dt.text((22, y + 48), "Automatic boot timer paused.", font=f_body, fill=TXT_BRIGHT)
        else:
            dt.text(
                (22, y + 48),
                f"Seconds until the highlighted choice will be started automatically: {sec}",
                font=f_body,
                fill=TXT_NORM,
            )

        # Tools section
        ty = 342
        dt.text((22, ty), "Tools:", font=f_body, fill=TXT_NORM)
        for j, it in enumerate(tools):
            idx = len(items) + j
            r = (22, ty + 24 + j * 34, 618, ty + 54 + j * 34)
            item_rects.append((r, idx))
            if idx == sel:
                dt.rectangle(r, fill=SEL_BG)
                dt.text((38, r[1] + 6), it["label"], font=f_item, fill=SEL_FG)
            else:
                dt.text((38, r[1] + 6), it["label"], font=f_item, fill=TXT_NORM)

        # Authentic Windows Boot Manager silver bottom bar
        dt.rectangle((0, 452, 639, 479), fill=BAR_BG)
        dt.text((16, 458), "ENTER / A = Choose", font=f_sm, fill=BAR_FG)
        dt.text((438, 458), "D-Pad / Touch = Select", font=f_sm, fill=BAR_FG)

        # Bottom screen: sleek dark touch controller
        db.rectangle((0, 0, 639, 32), fill=(24, 28, 36))
        db.text((20, 8), f"Selected: {all_items[sel]['label']}", font=f_body, fill=(210, 220, 235))

        for rect, txt, bg_c, fg_c in [
            (BTN_UP, "▲  UP", (34, 40, 52), (235, 240, 248)),
            (BTN_DN, "▼  DOWN", (34, 40, 52), (235, 240, 248)),
            (BTN_GO, "ENTER\nStart OS", (32, 92, 168), (255, 255, 255)),
            (BTN_PAUSE, "Resume Timer" if paused else f"Pause Auto-Boot ({sec}s)", (42, 46, 56), (220, 225, 232)),
        ]:
            db.rounded_rectangle(rect, radius=6, fill=bg_c, outline=(110, 125, 148), width=2)
            lines = txt.split("\n")
            cy = (rect[1] + rect[3]) // 2 - (len(lines) * 11)
            for ln in lines:
                bbox = db.textbbox((0, 0), ln, font=f_btn)
                tw = bbox[2] - bbox[0]
                cx = (rect[0] + rect[2] - tw) // 2
                db.text((cx, cy), ln, font=f_btn, fill=fg_c)
                cy += 24

        win.blit_pair(top, bot)

    def hit(px, py, rect):
        return rect[0] <= px <= rect[2] and rect[1] <= py <= rect[3]

    chosen = None
    while chosen is None:
        now = time.monotonic()
        if not paused:
            countdown -= (now - last_tick)
            if countdown <= 0:
                chosen = all_items[sel]
                break
            if int(math.ceil(countdown)) != last_sec_drawn:
                dirty = True
        last_tick = now

        if dirty:
            dirty = False
            render()

        events = win.poll_events(timeout=0.08)
        for ev in events:
            etype = ev[0]
            if etype == "expose":
                dirty = True
            elif etype == "key":
                k = ev[1]
                if k in ("Up", "KP_Up"):
                    sel = (sel - 1) % len(all_items)
                    paused = True
                    dirty = True
                elif k in ("Down", "KP_Down", "Tab"):
                    sel = (sel + 1) % len(all_items)
                    paused = True
                    dirty = True
                elif k in ("Return", "KP_Enter", "space"):
                    chosen = all_items[sel]
                elif k in ("Escape",):
                    paused = True
                    dirty = True
            elif etype == "tap":
                px, py = ev[1], ev[2]
                if py < 480:
                    for r, idx in item_rects:
                        if hit(px, py, r):
                            if idx == sel:
                                chosen = all_items[sel]
                            else:
                                sel = idx
                                paused = True
                                dirty = True
                            break
                else:
                    by = py - 480
                    if hit(px, by, BTN_UP):
                        sel = (sel - 1) % len(all_items)
                        paused = True
                        dirty = True
                    elif hit(px, by, BTN_DN):
                        sel = (sel + 1) % len(all_items)
                        paused = True
                        dirty = True
                    elif hit(px, by, BTN_GO):
                        chosen = all_items[sel]
                    elif hit(px, by, BTN_PAUSE):
                        paused = not paused
                        dirty = True

    if chosen["session"] == "__recovery__":
        os.execv("/usr/local/sbin/rgds-stage1-setup.py", ["/usr/local/sbin/rgds-stage1-setup.py"])
        return

    apply_session_choice(chosen["session"])
    play_boot_transition(win, chosen["key"])


if __name__ == "__main__":
    main()
