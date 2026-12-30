#!/usr/bin/env python3
"""
Anbernic RG DS — Windows 7 Stage 3: Set Up Windows (Official OOBE)
Top screen (640x480): Authentic Windows 7 "Set Up Windows" wizard card with
                      genuine runtime-extracted basebrd.dll Windows 7 logo.
Bottom screen (640x480): Official Windows 7 wallpaper (img0.jpg) + 2/3-height
                         (640x320) Windows 7 Aero Glass On-Screen Keyboard (osk.exe).
"""
import json
import os
import re
import subprocess
import sys
import time
from PIL import Image, ImageDraw

sys.path.insert(0, "/usr/local/sbin")
sys.path.insert(0, "/usr/local/lib/rgds")

from win7_osk_render import AeroOSKRenderer
from win7_setup_ui import (
    STATE_DIR, Win7DualWindow, get_font, load_cover_bg, draw_win7_logo, draw_setup_dialog,
    draw_win7_button, draw_aero_progress, in_rect,
)

AERO_SWATCHES = [
    ("Sky",      0x6B74B8FC, (116, 184, 252)),
    ("Cobalt",   0x6B3B78D8, (59, 120, 216)),
    ("Twilight", 0x6B4854A8, (72, 84, 168)),
    ("Sea",      0x6B32A8B8, (50, 168, 184)),
    ("Emerald",  0x6B3CA868, (60, 168, 104)),
    ("Ruby",     0x6BC83E4B, (200, 62, 75)),
    ("Violet",   0x6B9452C4, (148, 82, 196)),
    ("Frost",    0x6BAAC4DC, (170, 196, 220)),
]


def scan_wifi():
    try:
        out = subprocess.check_output(
            ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "yes"],
            stderr=subprocess.DEVNULL, timeout=10,
        ).decode("utf-8", "ignore")
        nets = []
        seen = set()
        for ln in out.splitlines():
            parts = ln.split(":")
            if len(parts) >= 2 and parts[0].strip() and parts[0] not in seen:
                seen.add(parts[0])
                nets.append((parts[0].strip(), parts[1].strip(), parts[2].strip() if len(parts) > 2 else ""))
        return nets[:6]
    except Exception:
        return []


def apply_oobe_settings(username, hostname, password, swatch_argb, transparent, display_mode, wifi_ssid, wifi_pass, on_step):
    on_step("Applying user account & computer name...", 20)
    clean_user = re.sub(r"[^a-zA-Z0-9_-]", "", username).lower() or "rgds"
    clean_host = re.sub(r"[^a-zA-Z0-9-]", "", hostname) or "RGDS-WIN7"

    # Set hostname
    try:
        subprocess.run(["hostnamectl", "set-hostname", clean_host], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        open("/etc/hostname", "w").write(clean_host + "\n")

    # Rename default rgds user if user chose a different username
    active_user = "rgds"
    if clean_user != "rgds" and subprocess.run(["id", clean_user], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        rc = subprocess.run(["usermod", "-l", clean_user, "-d", f"/home/{clean_user}", "-m", "rgds"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if rc == 0:
            subprocess.run(["groupmod", "-n", clean_user, "rgds"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            active_user = clean_user
    elif subprocess.run(["id", clean_user], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        active_user = clean_user

    # Update any hardcoded /home/rgds paths in wine-box64 wrappers, prefix JSON, and H: symlink!
    if active_user != "rgds":
        new_home = f"/home/{active_user}"
        w4w_local = os.path.join(new_home, "win4wine", ".local")
        for pattern in (
            os.path.join(w4w_local, "prefix-win7", "*.json"),
            os.path.join(w4w_local, "wine-box64", "bin", "*"),
        ):
            import glob
            for fp in glob.glob(pattern):
                if os.path.isfile(fp):
                    try:
                        txt = open(fp, "r", errors="ignore").read()
                        if "/home/rgds" in txt:
                            open(fp, "w").write(txt.replace("/home/rgds", new_home))
                    except Exception:
                        pass
        h_link = os.path.join(w4w_local, "prefix-win7", "dosdevices", "h:")
        if os.path.lexists(h_link):
            try:
                os.unlink(h_link)
            except OSError:
                pass
        if os.path.isdir(os.path.dirname(h_link)):
            os.symlink(new_home, h_link)
        # Also rewrite wine-box64/{lib,share,win4wine-patches} symlinks so wine.inf resolves cleanly!
        for sub in ("lib", "share", "win4wine-patches"):
            src_sub = os.path.join(w4w_local, "wine-install", sub)
            dst_sub = os.path.join(w4w_local, "wine-box64", sub)
            if os.path.exists(src_sub) and os.path.isdir(os.path.dirname(dst_sub)):
                try:
                    if os.path.lexists(dst_sub):
                        os.unlink(dst_sub)
                    os.symlink(src_sub, dst_sub)
                except OSError:
                    pass

    if password:
        subprocess.run(["chpasswd"], input=f"{active_user}:{password}\n", text=True, check=False)

    # Connect Wi-Fi if requested
    if wifi_ssid:
        on_step(f"Connecting to {wifi_ssid}...", 45)
        cmd = ["nmcli", "dev", "wifi", "connect", wifi_ssid]
        if wifi_pass:
            cmd += ["password", wifi_pass]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)

    # Apply Aero Glass DWM color & transparency to Wine registry
    on_step("Applying Aero Glass color & display settings...", 70)
    home_dir = f"/home/{active_user}"
    w4w_dir = os.path.join(home_dir, "win4wine")
    wine_bin = os.path.join(w4w_dir, ".local/wine-box64/bin/wine")
    prefix = os.path.join(w4w_dir, ".local/prefix-win7")
    if os.path.exists(wine_bin) and os.path.isdir(prefix):
        env = os.environ.copy()
        env["WINEPREFIX"] = prefix
        env.pop("DISPLAY", None)
        env.pop("XAUTHORITY", None)
        hex_col = f"0x{swatch_argb:08X}"
        opaque_val = "0" if transparent else "1"
        for rc_cmd in (
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationColor", "/t", "REG_DWORD", "/d", hex_col, "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationAfterglow", "/t", "REG_DWORD", "/d", hex_col, "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationOpaqueBlend", "/t", "REG_DWORD", "/d", opaque_val, "/f"],
        ):
            subprocess.run(["sudo", "-u", active_user, "-H", "env", "-u", "DISPLAY", "-u", "XAUTHORITY",
                            f"WINEPREFIX={prefix}", wine_bin] + rc_cmd,
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Ensure Start Menu profile picture exists for the chosen username
        import shutil as _sh
        pic_dir = os.path.join(prefix, "drive_c", "ProgramData", "Microsoft", "User Account Pictures")
        if os.path.exists(os.path.join(pic_dir, "user.bmp")):
            _sh.copy2(os.path.join(pic_dir, "user.bmp"), os.path.join(pic_dir, f"{active_user}.bmp"))

    # Save display mode & win7-session.json (pointing to active_user's win4wine prefix!)
    with open(os.path.join(STATE_DIR, "display_mode"), "w") as f:
        f.write(display_mode + "\n")
    session_cfg = {
        "prefix": prefix,
        "wine": wine_bin,
        "shell": "win7",
        "locale": "en_US.UTF-8",
        "aero_glass": True,
        "tear_free": True,
        "readiness_timeout": 120,
    }
    for cfg_dir in (os.path.join(home_dir, ".config/win4wine"), os.path.join(w4w_dir, ".local/state")):
        os.makedirs(cfg_dir, exist_ok=True)
        for fname in ("win7-session.json", "session.json"):
            with open(os.path.join(cfg_dir, fname), "w") as f:
                json.dump(session_cfg, f, indent=2)
    # One-shot marker so the very first logon splash shows "Preparing your desktop..."
    open(os.path.join(home_dir, ".config/win4wine/.first-logon"), "w").write("1\n")
    # Re-run session/install.sh --win7 if username changed so /usr/local/bin/windows7-shell-session points cleanly
    sess_install = os.path.join(w4w_dir, "session/install.sh")
    if os.path.exists(sess_install):
        inst_env = os.environ.copy()
        inst_env["HOME"] = home_dir
        subprocess.run(["bash", sess_install, "--win7"], cwd=w4w_dir, env=inst_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["chown", "-R", f"{active_user}:{active_user}", home_dir], check=False)

    # Mark setup complete and hand off to LightDM (win7-greeter -> Windows 7 Aero Desktop!)
    on_step("Preparing your desktop...", 95)
    with open(os.path.join(STATE_DIR, "state"), "w") as f:
        f.write("done\n")
    subprocess.run(["systemctl", "disable", "rgds-firstboot.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["systemctl", "enable", "lightdm.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["sync"])
    on_step("Preparing your desktop...", 100)
    time.sleep(0.8)
    subprocess.run(["systemctl", "start", "--no-block", "lightdm.service"])
    sys.exit(0)


def main():
    win = Win7DualWindow("Set Up Windows")

    # Bottom 640x480 official Win7 wallpaper + 2/3-height (640x320) Aero Glass osk.exe
    bot_bg = load_cover_bg(640, 480, prefer_wallpaper=True)
    osk_y_in_bot = 160  # bottom 2/3: y = 160..480 (320px tall)
    osk_backdrop = bot_bg.crop((0, osk_y_in_bot, 640, 480))
    osk = AeroOSKRenderer(width=640, height=320, greeter_mode=False, oobe_mode=True, backdrop_img=osk_backdrop)

    page = 0  # 0=User/Host, 1=Password, 2=Aero Color & Display, 3=Wi-Fi, 4=Finalizing
    fields = {
        "user": "User",
        "host": "RGDS-WIN7",
        "pass": "",
        "pass2": "",
        "wifi_pass": "",
    }
    active_field = "user"
    sel_swatch = 0
    transparent = True
    display_mode = "split"  # "split" or "unified"
    wifi_nets = []
    sel_wifi = -1
    wifi_scanned = False

    shift_on = False
    caps_on = False
    pressed_key = None

    next_rect = (504, 412, 594, 442)
    back_rect = (404, 412, 494, 442)
    skip_rect = (304, 412, 394, 442)

    def draw_input(draw, rect, text, focused=False, masked=False):
        x0, y0, x1, y1 = rect
        bc = (44, 134, 198, 255) if focused else (164, 174, 184, 255)
        bw = 2 if focused else 1
        draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 255, 255), outline=bc, width=bw)
        disp = ("•" * len(text)) if masked else text
        if focused:
            disp += "|"
        draw.text((x0 + 8, y0 + 7), disp[-36:], font=get_font(13, False), fill=(18, 26, 36, 255))

    def draw_ui(final_msg=None, final_pct=None):
        canvas = Image.new("RGBA", (640, 960), (0, 0, 0, 255))
        top = load_cover_bg(640, 480, prefer_wallpaper=True)
        ix0, iy0, ix1, iy1 = draw_setup_dialog(top, title="Set Up Windows", active_step=None, show_close=False)
        d = ImageDraw.Draw(top)

        # Official Windows 7 OOBE white card header with real basebrd.dll dark-text Windows 7 logo!
        draw_win7_logo(top, 320, iy0 + 34, dark_text=True, max_w=245, max_h=46)
        d.line([(ix0 + 16, iy0 + 66), (ix1 - 16, iy0 + 66)], fill=(226, 232, 238, 255), width=1)

        if page == 0:
            d.text((ix0 + 24, iy0 + 80), "Type a user name (for example, John).", font=get_font(16, False), fill=(0, 51, 153, 255))
            d.text((ix0 + 24, iy0 + 104), "Your user account gives you your own desktop and settings.", font=get_font(11, False), fill=(92, 102, 114, 255))
            d.text((ix0 + 24, iy0 + 132), "Type a user name (for example, John):", font=get_font(12, False), fill=(36, 44, 54, 255))
            draw_input(d, (ix0 + 24, iy0 + 154, ix0 + 360, iy0 + 184), fields["user"], focused=(active_field == "user"))
            d.text((ix0 + 24, iy0 + 200), "Type a computer name:", font=get_font(12, False), fill=(36, 44, 54, 255))
            draw_input(d, (ix0 + 24, iy0 + 222, ix0 + 360, iy0 + 252), fields["host"], focused=(active_field == "host"))
            d.text((ix0 + 24, iy0 + 260), "This name identifies your computer on the network.", font=get_font(11, False), fill=(116, 124, 134, 255))
            draw_win7_button(top, next_rect, "Next", primary=True)

        elif page == 1:
            d.text((ix0 + 24, iy0 + 80), "Set a password for your account", font=get_font(16, False), fill=(0, 51, 153, 255))
            d.text((ix0 + 24, iy0 + 104), "Leave blank to keep default login password (rgds).", font=get_font(11, False), fill=(92, 102, 114, 255))
            d.text((ix0 + 24, iy0 + 132), "Type a password (recommended):", font=get_font(12, False), fill=(36, 44, 54, 255))
            draw_input(d, (ix0 + 24, iy0 + 154, ix0 + 360, iy0 + 184), fields["pass"], focused=(active_field == "pass"), masked=True)
            d.text((ix0 + 24, iy0 + 200), "Retype your password:", font=get_font(12, False), fill=(36, 44, 54, 255))
            draw_input(d, (ix0 + 24, iy0 + 222, ix0 + 360, iy0 + 252), fields["pass2"], focused=(active_field == "pass2"), masked=True)
            if fields["pass"] != fields["pass2"] and fields["pass2"]:
                d.text((ix0 + 24, iy0 + 260), "Passwords do not match.", font=get_font(11, True), fill=(185, 36, 32, 255))
            draw_win7_button(top, back_rect, "Back")
            draw_win7_button(top, next_rect, "Next", primary=True, disabled=(fields["pass"] != fields["pass2"]))

        elif page == 2:
            d.text((ix0 + 24, iy0 + 80), "Choose your Aero glass color & display mode", font=get_font(16, False), fill=(0, 51, 153, 255))
            d.text((ix0 + 24, iy0 + 106), "Window Color (Aero Glass):", font=get_font(12, False), fill=(36, 44, 54, 255))
            for i, (name, _, rgb) in enumerate(AERO_SWATCHES):
                sx = ix0 + 24 + i * 68
                sy = iy0 + 128
                d.rounded_rectangle([sx, sy, sx + 56, sy + 40], radius=4, fill=(*rgb, 255),
                                    outline=(18, 86, 168, 255) if i == sel_swatch else (120, 134, 148, 255),
                                    width=3 if i == sel_swatch else 1)
                d.text((sx + 4, sy + 44), name, font=get_font(10, i == sel_swatch), fill=(36, 44, 54, 255))

            # Enable transparency checkbox
            cx, cy = ix0 + 24, iy0 + 196
            d.rectangle([cx, cy, cx + 16, cy + 16], fill=(255, 255, 255, 255), outline=(92, 112, 134, 255), width=1)
            if transparent:
                d.line([(cx + 3, cy + 8), (cx + 7, cy + 12), (cx + 13, cy + 4)], fill=(22, 118, 204, 255), width=2)
            d.text((cx + 24, cy), "Enable transparency (32-bit ARGB Aero Glass)", font=get_font(12, False), fill=(26, 34, 44, 255))

            # Display mode cards
            d.text((ix0 + 24, iy0 + 230), "RG DS Dual-Screen Layout:", font=get_font(12, False), fill=(36, 44, 54, 255))
            for idx, (mid, title, sub) in enumerate((
                ("split", "Split Dual (2x 640x480, Recommended)", "Apps on top screen, Superbar & Start on bottom"),
                ("unified", "Unified Desktop (640x960)", "Single tall desktop spanning both displays"),
            )):
                rx0, ry0 = ix0 + 24 + idx * 276, iy0 + 252
                rx1, ry1 = rx0 + 264, ry0 + 58
                sel = (display_mode == mid)
                d.rounded_rectangle([rx0, ry0, rx1, ry1], radius=4,
                                    fill=(226, 240, 254, 255) if sel else (246, 248, 250, 255),
                                    outline=(36, 124, 202, 255) if sel else (180, 188, 196, 255),
                                    width=2 if sel else 1)
                d.text((rx0 + 10, ry0 + 10), title, font=get_font(11, True), fill=(18, 42, 74, 255))
                d.text((rx0 + 10, ry0 + 30), sub, font=get_font(10, False), fill=(72, 84, 96, 255))

            draw_win7_button(top, back_rect, "Back")
            draw_win7_button(top, next_rect, "Next", primary=True)

        elif page == 3:
            d.text((ix0 + 24, iy0 + 80), "Connect to a wireless network", font=get_font(16, False), fill=(0, 51, 153, 255))
            d.rectangle([ix0 + 24, iy0 + 112, ix1 - 24, iy0 + 246], fill=(255, 255, 255, 255), outline=(160, 172, 184, 255))
            if not wifi_nets:
                d.text((ix0 + 36, iy0 + 168), "No wireless networks found (tap Skip to continue offline).",
                       font=get_font(12, False), fill=(96, 106, 118, 255))
            else:
                for i, (ssid, sig, sec) in enumerate(wifi_nets):
                    ry0 = iy0 + 116 + i * 21
                    if i == sel_wifi:
                        d.rectangle([ix0 + 26, ry0, ix1 - 26, ry0 + 20], fill=(214, 234, 252, 255))
                    d.text((ix0 + 34, ry0 + 3), f"{ssid[:34]}", font=get_font(11, i == sel_wifi), fill=(18, 26, 36, 255))
                    d.text((ix1 - 125, ry0 + 3), f"{sig}% {sec[:8]}", font=get_font(10, False), fill=(74, 86, 98, 255))
            d.text((ix0 + 24, iy0 + 256), "Security key:", font=get_font(12, False), fill=(36, 44, 54, 255))
            draw_input(d, (ix0 + 24, iy0 + 276, ix0 + 360, iy0 + 306), fields["wifi_pass"], focused=(active_field == "wifi_pass"), masked=True)
            draw_win7_button(top, skip_rect, "Skip")
            draw_win7_button(top, back_rect, "Back")
            draw_win7_button(top, next_rect, "Finish", primary=True)

        elif page == 4:
            d.text((ix0 + 24, iy0 + 108), "Windows is finalizing your settings", font=get_font(17, False), fill=(0, 51, 153, 255))
            d.text((ix0 + 24, iy0 + 144), final_msg or "Preparing your desktop...", font=get_font(12, False), fill=(52, 62, 74, 255))
            draw_aero_progress(top, (ix0 + 24, iy0 + 184, ix1 - 24, iy0 + 204), final_pct or 15)

        # Bottom screen: Official Win7 wallpaper + 2/3-height Aero Glass On-Screen Keyboard (osk.exe)
        bot = bot_bg.copy()
        if page in (0, 1, 3):
            osk_img = osk.render(shift_on=shift_on, caps_on=caps_on, pressed_key=pressed_key)
            bot.paste(osk_img, (0, osk_y_in_bot), osk_img)
        else:
            draw_win7_logo(bot, 320, 240, dark_text=False, max_w=280, max_h=56)

        canvas.paste(top, (0, 0))
        canvas.paste(bot, (0, 480))
        win.blit(canvas)

    def apply_key_to_field(ksym, lbl, slbl):
        nonlocal shift_on, caps_on
        if active_field not in fields:
            return
        cur = fields[active_field]
        if ksym == "BackSpace":
            fields[active_field] = cur[:-1]
        elif ksym == "space":
            fields[active_field] = cur + " "
        elif ksym == "Return":
            pass
        elif ksym == "Shift_L":
            shift_on = not shift_on
        elif ksym == "Caps_Lock":
            caps_on = not caps_on
        elif len(lbl) == 1:
            use_shift = shift_on ^ (caps_on and lbl.isalpha())
            fields[active_field] = (cur + (slbl if use_shift else lbl))[:32]
            shift_on = False

    draw_ui()
    while True:
        ev = win.poll_event(0.08)
        if not ev:
            continue
        if ev[0] == "click":
            px, py = ev[1], ev[2]
            # Handle bottom 2/3 Aero Glass OSK touches on text pages
            if page in (0, 1, 3) and py >= 480 + osk_y_in_bot:
                k = osk.hit_key(px, py - (480 + osk_y_in_bot))
                if k:
                    pressed_key = k
                    apply_key_to_field(k["ksym"], k["lbl"], k["slbl"])
                    draw_ui()
                    time.sleep(0.04)
                    pressed_key = None
                    draw_ui()
                continue

            if page == 0:
                if in_rect(px, py, (49, 204, 385, 234)):
                    active_field = "user"
                elif in_rect(px, py, (49, 272, 385, 302)):
                    active_field = "host"
                elif in_rect(px, py, next_rect):
                    page = 1
                    active_field = "pass"
                draw_ui()

            elif page == 1:
                if in_rect(px, py, (49, 204, 385, 234)):
                    active_field = "pass"
                elif in_rect(px, py, (49, 272, 385, 302)):
                    active_field = "pass2"
                elif in_rect(px, py, back_rect):
                    page = 0
                    active_field = "user"
                elif in_rect(px, py, next_rect) and fields["pass"] == fields["pass2"]:
                    page = 2
                draw_ui()

            elif page == 2:
                for i in range(len(AERO_SWATCHES)):
                    sx = 49 + i * 68
                    if in_rect(px, py, (sx, 178, sx + 56, 224)):
                        sel_swatch = i
                if in_rect(px, py, (49, 240, 420, 268)):
                    transparent = not transparent
                if in_rect(px, py, (49, 300, 313, 360)):
                    display_mode = "split"
                elif in_rect(px, py, (325, 300, 589, 360)):
                    display_mode = "unified"
                elif in_rect(px, py, back_rect):
                    page = 1
                    active_field = "pass"
                elif in_rect(px, py, next_rect):
                    page = 3
                    active_field = "wifi_pass"
                    if not wifi_scanned:
                        wifi_nets = scan_wifi()
                        wifi_scanned = True
                        sel_wifi = 0 if wifi_nets else -1
                draw_ui()

            elif page == 3:
                for i in range(len(wifi_nets)):
                    ry0 = 166 + i * 21
                    if 49 <= px <= 590 and ry0 <= py <= ry0 + 20:
                        sel_wifi = i
                if in_rect(px, py, (49, 326, 385, 356)):
                    active_field = "wifi_pass"
                elif in_rect(px, py, back_rect):
                    page = 2
                elif in_rect(px, py, skip_rect) or in_rect(px, py, next_rect):
                    use_wifi = (not in_rect(px, py, skip_rect)) and (0 <= sel_wifi < len(wifi_nets))
                    ssid = wifi_nets[sel_wifi][0] if use_wifi else ""
                    page = 4
                    apply_oobe_settings(
                        fields["user"], fields["host"], fields["pass"],
                        AERO_SWATCHES[sel_swatch][1], transparent, display_mode,
                        ssid, fields["wifi_pass"],
                        lambda m, p: draw_ui(m, p),
                    )
                draw_ui()


if __name__ == "__main__":
    main()
