#!/usr/bin/env python3
"""
Stage 3 of 3 — Official Windows XP OOBE (Runtime-Extracted I386 Assets).

Runs on Boot 3 right after the native 640x480 Windows XP Professional Plymouth boot screen:
  - Plays TITLE.WMA (looped via ffmpeg -> aplay/pw-play over RK817 HPOL/HPOR speakers)
    and authentic CLICKERX.WAV on button taps!
  - Step 1: "Welcome to Microsoft Windows" — Display Mode (Unified 640x960 vs Split Dual 640x480)
            & Speaker Volume / Test XP Startup Sound / Mute toggle.
  - Step 2: "Connect to the Internet" — Live nmcli Wi-Fi picker + integrated touch keyboard
            (automatically pre-filled / skippable if already connected in Stage 2).
  - Step 3: "Who will use this computer?" — Real username, optional password (blank = auto-login),
            5 real XP user pictures (beach, frog, guitar, soccer, chess) updating the top preview
            tile live, plus integrated classic beige XP QWERTY touch keyboard.
  - Step 4: "Thank you!" — Final completion summary + emerald Finish button -> applies account,
            avatar, display mode, disables rgds-firstboot.service, enables & starts LightDM ->
            Windows XP Welcome screen / Desktop + XP Startup chime!
"""
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from PIL import Image, ImageDraw

_spec = importlib.util.spec_from_file_location("rgds_ui_common", "/usr/local/sbin/rgds-ui-common.py")
ui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui)

ASSETS = "/var/lib/rgds-setup/xp-assets"
STATE_FILE = "/var/lib/rgds-setup/state"
BASE_USER = "rgds"
PIC_NAMES = ["beach.bmp", "frog.bmp", "guitar.bmp", "soccer.bmp", "chess.bmp"]


class MusicPlayer:
    """Loops runtime-extracted TITLE.WMA through ALSA/PipeWire with clean Mute/Stop."""

    def __init__(self, wma_path, click_wav):
        self.wma = wma_path
        self.click_wav = click_wav
        self.muted = False
        self.proc = None

    def start(self):
        if not os.path.exists(self.wma) or self.muted:
            return
        self.stop()
        if shutil.which("ffmpeg") and shutil.which("aplay"):
            cmd = (
                f"while true; do "
                f"ffmpeg -v error -i '{self.wma}' -f wav -ac 2 -ar 48000 - | aplay -q -D plughw:0,0; "
                f"sleep 0.5; done"
            )
            self.proc = subprocess.Popen(["bash", "-c", cmd], preexec_fn=os.setsid)

    def stop(self):
        if self.proc:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except Exception:
                pass
            self.proc = None

    def toggle_mute(self):
        self.muted = not self.muted
        if self.muted:
            self.stop()
        else:
            self.start()

    def click(self):
        if os.path.exists(self.click_wav) and shutil.which("aplay"):
            subprocess.Popen(["aplay", "-q", "-D", "plughw:0,0", self.click_wav],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def set_hw_volume(pct):
    # Map 0..100% -> 140..255 on RK817 (audible useful range)
    hw = 0 if pct <= 0 else int(145 + (pct / 100.0) * 110)
    subprocess.run(["amixer", "-c", "0", "cset", "name=Playback Mux", "HP"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["amixer", "-c", "0", "cset", "name=Internal Speakers Switch", "on"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["amixer", "-c", "0", "cset", "name=Master Playback Volume", f"{hw},{hw}"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def scan_wifi():
    try:
        out = subprocess.check_output(
            ["nmcli", "-t", "-f", "SSID,SECURITY,SIGNAL", "dev", "wifi", "list", "--rescan", "yes"],
            stderr=subprocess.DEVNULL, text=True, timeout=10,
        )
        seen = {}
        for line in out.splitlines():
            p = line.split(":")
            if len(p) >= 3 and p[0].strip():
                ssid, sec, sig = p[0].strip(), p[1].strip() or "Open", int(p[2]) if p[2].isdigit() else 0
                if ssid not in seen or sig > seen[ssid][1]:
                    seen[ssid] = (sec, sig)
        return sorted([(k, v[0], v[1]) for k, v in seen.items()], key=lambda x: -x[2])[:5]
    except Exception:
        return []


def current_wifi():
    try:
        out = subprocess.check_output(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"],
                                      stderr=subprocess.DEVNULL, text=True, timeout=4)
        for line in out.splitlines():
            if line.startswith("yes:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def finalize_system(display_name, password, pic_name, unified_mode):
    """Applies user display name/password/avatar, display mode, disables firstboot, enables LightDM."""
    clean_display = display_name.strip() or "RG DS User"
    # Set full display name (GECOS) shown on Windows XP Welcome screen
    subprocess.run(["chfn", "-f", clean_display, BASE_USER], stderr=subprocess.DEVNULL, check=False)

    # Set password (or configure LightDM autologin if user left password blank!)
    autologin_conf = "/etc/lightdm/lightdm.conf.d/60-rgds-autologin.conf"
    if password:
        subprocess.run(["chpasswd"], input=f"{BASE_USER}:{password}\n", text=True, check=False)
        if os.path.exists(autologin_conf):
            os.unlink(autologin_conf)
    else:
        with open(autologin_conf, "w") as f:
            f.write(f"[Seat:*]\nautologin-user={BASE_USER}\nautologin-user-timeout=0\n")

    # Install chosen XP user picture to both ~/.face and AccountsService + welcome.json
    pic_src = os.path.join(ASSETS, "pics", pic_name)
    if os.path.exists(pic_src):
        home = f"/home/{BASE_USER}"
        shutil.copy2(pic_src, os.path.join(home, ".face"))
        subprocess.run(["chown", f"{BASE_USER}:{BASE_USER}", os.path.join(home, ".face")], check=False)
        os.makedirs("/var/lib/AccountsService/icons", exist_ok=True)
        shutil.copy2(pic_src, f"/var/lib/AccountsService/icons/{BASE_USER}")
        os.chmod(f"/var/lib/AccountsService/icons/{BASE_USER}", 0o644)

    # Keep Wine UseXRandR=N so XP Explorer & Start Menu span cleanly without low-res warnings,
    # while X11 RandR honors ~/.config/rgds-display-mode ("split" = 2x 640x480, "unified" = 640x960).
    subprocess.run(
        ["su", "-", BASE_USER, "-c",
         'for PFX in ~/win4wine/.local/shared ~/win4wine/.local/shells/xp; do '
         '  [ -d "$PFX" ] || continue; '
         '  env -u DISPLAY WINEPREFIX="$PFX" ~/win4wine/.local/wine-box64/bin/wine reg add '
         '    "HKCU\\\\Software\\\\Wine\\\\X11 Driver" /v UseXRandR /t REG_SZ /d N /f >/dev/null 2>&1 || true; '
         'done'],
        check=False,
    )
    cfg_dir = os.path.join(f"/home/{BASE_USER}", ".config")
    os.makedirs(cfg_dir, exist_ok=True)
    mode_file = os.path.join(cfg_dir, "rgds-display-mode")
    with open(mode_file, "w") as f:
        f.write("unified\n" if unified_mode else "split\n")
    subprocess.run(["chown", "-R", f"{BASE_USER}:{BASE_USER}", cfg_dir], check=False)
    if os.path.exists("/usr/local/sbin/rgds-setup-desktop-browser.sh"):
        subprocess.run(["/usr/local/sbin/rgds-setup-desktop-browser.sh", BASE_USER], check=False)

    subprocess.run(["alsactl", "store"], stderr=subprocess.DEVNULL, check=False)
    with open(STATE_FILE, "w") as f:
        f.write("done\n")
    subprocess.run(["systemctl", "disable", "rgds-firstboot.service"], check=False)
    subprocess.run(["systemctl", "enable", "lightdm.service"], check=False)
    subprocess.run(["sync"], check=False)
    subprocess.run(["sync"], check=False)


def main():
    win = ui.DualScreenWindow("Windows XP Out-of-Box Experience")

    f_title = ui.load_xp_font(ASSETS, "framd.ttf", 27)
    f_title_sm = ui.load_xp_font(ASSETS, "framd.ttf", 22)
    f_sub = ui.load_xp_font(ASSETS, "trebucbd.ttf", 15)
    f_tah_b = ui.load_xp_font(ASSETS, "tahomabd.ttf", 13)
    f_tah_b12 = ui.load_xp_font(ASSETS, "tahomabd.ttf", 12)
    f_tah = ui.load_xp_font(ASSETS, "tahoma.ttf", 12)
    f_tah11 = ui.load_xp_font(ASSETS, "tahoma.ttf", 11)
    f_tah13 = ui.load_xp_font(ASSETS, "tahoma.ttf", 13)
    f_key = ui.load_xp_font(ASSETS, "tahomabd.ttf", 14)

    oobe_dir = os.path.join(ASSETS, "oobe")
    oobe_bg = Image.open(os.path.join(oobe_dir, "newmark8.jpg")).convert("RGB").resize((640, 480), Image.Resampling.LANCZOS)
    oobe_top = Image.open(os.path.join(oobe_dir, "newtop8.jpg")).convert("RGB").resize((640, 50), Image.Resampling.LANCZOS)
    oobe_btm = Image.open(os.path.join(oobe_dir, "newbtm8.jpg")).convert("RGB").resize((640, 50), Image.Resampling.LANCZOS)
    oobe_logo = Image.open(os.path.join(oobe_dir, "mslogo.jpg")).convert("RGB").resize((220, 35), Image.Resampling.LANCZOS)
    btn_next = Image.open(os.path.join(oobe_dir, "nextup.jpg")).convert("RGB")
    btn_back = Image.open(os.path.join(oobe_dir, "backup.jpg")).convert("RGB")
    qmark = Image.open(os.path.join(oobe_dir, "qmark.gif")).convert("RGBA")
    ico_done = Image.open(os.path.join(ASSETS, "winntbbu", "bmp_104.png")).convert("RGB")

    pics = {}
    for pn in PIC_NAMES:
        p = os.path.join(ASSETS, "pics", pn)
        if os.path.exists(p):
            pics[pn] = Image.open(p).convert("RGB")

    # Initialize RK817 stereo speakers & start ambient TITLE.WMA!
    volume_pct = 50
    set_hw_volume(volume_pct)
    music = MusicPlayer(os.path.join(oobe_dir, "title.wma"), os.path.join(oobe_dir, "clickerx.wav"))
    music.start()

    kb = ui.TouchKeyboard(y_top=206, y_bot=430, font_key=f_key, font_mod=f_tah_b12)

    # Wizard state: step 0=Welcome/Audio, 1=Wi-Fi, 2=Account/Avatar, 3=Thank You
    step = 0
    unified_mode = False
    fallback_note = ""
    if os.path.exists("/var/lib/rgds-setup/stage2-fallback.txt"):
        try:
            fallback_note = open("/var/lib/rgds-setup/stage2-fallback.txt").read().strip()
        except Exception:
            fallback_note = "Win4Wine bridge was rebuilt from source on-device during Stage 2."

    wifi_ssid = current_wifi()
    nets = []
    sel_net = 0
    wifi_pw = ""
    wifi_typing = False
    wifi_status = f"Connected to {wifi_ssid}" if wifi_ssid else "Tap Rescan or select a network."

    username = "RG DS Player"
    password = ""
    active_field = "user"  # "user" | "pass"
    sel_pic = 0
    finishing = False

    def bg_scan():
        nonlocal nets, wifi_status
        res = scan_wifi()
        nets = res
        wifi_status = f"Connected: {wifi_ssid}" if wifi_ssid else (f"Found {len(res)} networks." if res else "No Wi-Fi found (tap Next to skip).")
        render()

    threading.Thread(target=bg_scan, daemon=True).start()

    def make_pane(with_logo=True):
        im = oobe_bg.copy()
        im.paste(oobe_top, (0, 0))
        im.paste(oobe_btm, (0, 430))
        if with_logo:
            im.paste(oobe_logo, (12, 6))
        return im

    def draw_balloon(im, draw, text):
        bal = (232, 330, 566, 404)
        draw.rounded_rectangle(bal, radius=8, fill=(255, 255, 225), outline=(0, 51, 153), width=1)
        draw.polygon([(565, 372), (582, 384), (565, 390)], fill=(255, 255, 225), outline=(0, 51, 153))
        draw.line([(565, 373), (565, 389)], fill=(255, 255, 225), width=2)
        ui.draw_wrapped(draw, (bal[0] + 12, bal[1] + 10), text, f_tah11, 314, fill=(0, 0, 0), line_h=15)
        im.paste(qmark, (582, 368), qmark)

    def draw_footer(bot, db, show_back, next_label):
        if show_back:
            bot.paste(btn_back, (18, 443))
            db.text((48, 447), "Back", font=f_sub, fill=(255, 255, 255))
        for i in range(4):
            cx = 266 + i * 20
            cy = 455
            col = (72, 218, 72) if i < step else ((255, 224, 96) if i == step else (92, 126, 206))
            db.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=col, outline=(210, 226, 255))
        lx = 532 if next_label == "Finish" else 544
        db.text((lx, 447), next_label, font=f_sub, fill=(255, 255, 255))
        bot.paste(btn_next, (592, 443))

    def render():
        top = make_pane(with_logo=True)
        dt = ImageDraw.Draw(top)
        bot = make_pane(with_logo=False)
        db = ImageDraw.Draw(bot)
        dt.text((18, 447), "Windows XP Out-of-Box Experience", font=f_tah11, fill=(185, 210, 255))

        if step == 0:
            ui.draw_shadow_text(dt, (34, 78), "Welcome to Microsoft Windows", f_title)
            ui.draw_wrapped(
                dt, (34, 130),
                "Thank you for installing Windows XP on your dual-screen handheld.\n\n"
                "Let's spend a few minutes setting up your computer so that it is ready to use.\n\n"
                "Choose your dual-screen display layout and test your internal speakers below, then tap Next.",
                f_tah13, 560, line_h=20, shadow=(0, 51, 153),
            )
            balloon_txt = (
                f"Welcome! Note: {fallback_note}"
                if fallback_note
                else "Hi! Welcome to Windows XP.\nTITLE.WMA is playing from your XP ISO. Tap Mute anytime to silence it."
            )
            draw_balloon(top, dt, balloon_txt)

            db.text((18, 16), "Step 1 of 4  —  Display Layout & Audio", font=f_sub, fill=(255, 255, 255))
            db.rounded_rectangle((20, 68, 620, 206), radius=6, fill=(104, 134, 220), outline=(170, 194, 245))
            db.text((34, 78), "Dual-Screen Display Mode:", font=f_tah_b, fill=(255, 255, 255))

            c1, c2 = (34, 100, 314, 190), (328, 100, 606, 190)
            for rect, sel, title, desc in [
                (c1, unified_mode, "Unified 640x960", "Single tall desktop canvas across both stacked screens."),
                (c2, not unified_mode, "Split Dual 640x480 (Rec.)", "Apps see 2 screens (maximize to 1 screen); switchable in tray."),
            ]:
                db.rounded_rectangle(rect, radius=5, fill=(238, 244, 255) if sel else (214, 228, 252),
                                     outline=(255, 168, 48) if sel else (130, 160, 225), width=3 if sel else 1)
                db.ellipse((rect[0] + 12, rect[1] + 16, rect[0] + 28, rect[1] + 32), fill=(255, 255, 255), outline=(0, 84, 227), width=2)
                if sel:
                    db.ellipse((rect[0] + 16, rect[1] + 20, rect[0] + 24, rect[1] + 28), fill=(36, 178, 36))
                db.text((rect[0] + 36, rect[1] + 16), title, font=f_tah_b12, fill=(0, 40, 120))
                ui.draw_wrapped(db, (rect[0] + 36, rect[1] + 36), desc, f_tah11, 230, fill=(45, 55, 75), line_h=15)

            db.rounded_rectangle((20, 222, 620, 356), radius=6, fill=(104, 134, 220), outline=(170, 194, 245))
            db.text((34, 232), "Internal Speakers (RK817) & Setup Music:", font=f_tah_b, fill=(255, 255, 255))
            db.text((36, 260), f"Volume ({volume_pct}%):", font=f_tah, fill=(240, 246, 255))
            db.rectangle((128, 262, 446, 274), fill=(62, 92, 180), outline=(190, 210, 250))
            knob_x = 128 + int((446 - 128) * (volume_pct / 100.0))
            db.rectangle((130, 264, max(130, knob_x), 272), fill=(72, 214, 72))
            db.rounded_rectangle((knob_x - 6, 255, knob_x + 6, 281), radius=2, fill=(240, 240, 236), outline=(0, 51, 153))
            ui.draw_xp_button(db, (462, 254, 604, 282), "Test Sound", f_tah11, primary=True)
            db.text((36, 306), "Music: " + ("Muted" if music.muted else "Playing TITLE.WMA (from your XP ISO)"), font=f_tah11, fill=(225, 238, 255))
            ui.draw_xp_button(db, (462, 300, 604, 328), "Unmute" if music.muted else "Mute Music", f_tah11)
            draw_footer(bot, db, False, "Next")

        elif step == 1:
            ui.draw_shadow_text(dt, (34, 78), "Let's check your Internet connection", f_title)
            ui.draw_wrapped(
                dt, (34, 130),
                f"Current Wi-Fi status: {wifi_ssid if wifi_ssid else 'Not connected yet'}\n\n"
                "Connect to a wireless network below, or tap Next to continue offline. "
                "You can also manage Wi-Fi anytime using the Windows XP Wireless Network Connection icon.",
                f_tah13, 560, line_h=20, shadow=(0, 51, 153),
            )
            draw_balloon(top, dt, "NetworkManager (nmcli) powers both this wizard and the Windows XP taskbar Wi-Fi icon!")

            db.text((18, 16), "Step 2 of 4  —  Wireless Network (Wi-Fi)", font=f_sub, fill=(255, 255, 255))
            if not wifi_typing:
                db.text((24, 62), wifi_status[:68], font=f_tah_b12, fill=(255, 238, 150))
                lb = (24, 86, 616, 286)
                db.rectangle(lb, fill=(255, 255, 255), outline=(0, 51, 153), width=2)
                ny = lb[1] + 8
                for idx, (ssid, sec, sig) in enumerate(nets[:5]):
                    sel = (idx == sel_net)
                    if sel:
                        db.rectangle((lb[0] + 3, ny - 2, lb[2] - 3, ny + 30), fill=(49, 106, 197))
                    db.text((lb[0] + 12, ny + 6), ssid[:30], font=f_tah_b12 if sel else f_tah, fill=(255, 255, 255) if sel else (0, 0, 0))
                    db.text((lb[2] - 130, ny + 6), f"{sec[:8]}  {sig}%", font=f_tah11, fill=(220, 235, 255) if sel else (96, 96, 96))
                    ny += 36
                ui.draw_xp_button(db, (24, 304, 146, 336), "Rescan Wi-Fi", f_tah11)
                ui.draw_xp_button(db, (474, 304, 616, 336), "Connect Selected", f_tah11, primary=True)
            else:
                ssid = nets[sel_net][0] if sel_net < len(nets) else ""
                db.text((24, 64), f"Enter password for {ssid}:", font=f_tah_b, fill=(255, 255, 255))
                db.rectangle((24, 88, 616, 122), fill=(255, 255, 255), outline=(0, 51, 153), width=2)
                db.text((34, 98), ("•" * len(wifi_pw)) + "|", font=f_tah13, fill=(0, 0, 0))
                ui.draw_xp_button(db, (24, 138, 136, 170), "Cancel", f_tah11)
                ui.draw_xp_button(db, (486, 138, 616, 170), "Connect Now", f_tah11, primary=True)
                kb.draw(db)
            draw_footer(bot, db, True, "Next")

        elif step == 2:
            ui.draw_shadow_text(dt, (34, 78), "Who will use this computer?", f_title)
            ui.draw_wrapped(
                dt, (34, 126),
                "Type your display name and pick a classic Windows XP profile picture below.",
                f_tah13, 560, line_h=19, shadow=(0, 51, 153),
            )
            ucard = (108, 198, 532, 292)
            dt.rounded_rectangle(ucard, radius=8, fill=(84, 118, 214), outline=(186, 208, 252), width=2)
            pn = PIC_NAMES[sel_pic]
            dt.rounded_rectangle((ucard[0] + 18, ucard[1] + 16, ucard[0] + 84, ucard[1] + 82), radius=4, fill=(255, 255, 255), outline=(255, 174, 48), width=2)
            if pn in pics:
                top.paste(pics[pn].resize((60, 60), Image.Resampling.NEAREST), (ucard[0] + 21, ucard[1] + 19))
            ui.draw_shadow_text(dt, (ucard[0] + 100, ucard[1] + 22), username or "RG DS User", f_title_sm, offset=(1, 1))
            dt.text((ucard[0] + 102, ucard[1] + 52), "Computer administrator", font=f_tah_b12, fill=(224, 238, 255))
            dt.text((ucard[0] + 102, ucard[1] + 69),
                    "Password protected  •  Login Touch Keyboard" if password else "Auto-login enabled (no password required)",
                    font=f_tah11, fill=(196, 218, 255))
            draw_balloon(top, dt, "Leave password blank for instant boot, or type one to use the Windows XP Welcome screen!")

            db.text((18, 16), "Step 3 of 4  —  Your Account & Picture", font=f_sub, fill=(255, 255, 255))
            db.text((22, 62), "Your name:", font=f_tah_b12, fill=(255, 255, 255))
            db.rectangle((22, 80, 310, 108), fill=(255, 255, 255),
                         outline=(255, 168, 48) if active_field == "user" else (127, 157, 185), width=2)
            db.text((30, 87), username + ("|" if active_field == "user" else ""), font=f_tah13, fill=(0, 0, 0))

            db.text((330, 62), "Password (optional):", font=f_tah_b12, fill=(255, 255, 255))
            db.rectangle((330, 80, 618, 108), fill=(255, 255, 255),
                         outline=(255, 168, 48) if active_field == "pass" else (127, 157, 185), width=2)
            db.text((338, 88), ("•" * len(password)) + ("|" if active_field == "pass" else ""), font=f_tah13, fill=(0, 0, 0))

            db.text((22, 118), "Account picture (from your XP ISO):", font=f_tah11, fill=(224, 238, 255))
            px = 22
            for idx, name in enumerate(PIC_NAMES):
                sel = (idx == sel_pic)
                db.rounded_rectangle((px, 136, px + 56, 192), radius=4, fill=(255, 255, 255),
                                     outline=(255, 168, 48) if sel else (0, 60, 140), width=3 if sel else 1)
                if name in pics:
                    bot.paste(pics[name].resize((48, 48), Image.Resampling.NEAREST), (px + 4, 140))
                px += 68
            kb.draw(db)
            draw_footer(bot, db, True, "Next")

        else:
            ui.draw_shadow_text(dt, (34, 78), "Thank you!", f_title)
            ui.draw_wrapped(
                dt, (34, 128),
                "Congratulations, you are ready to go!\n\n"
                "Here is what you just accomplished:\n"
                "  • Installed Windows XP Professional SP3 on your RG DS\n"
                "  • Configured dual independent touchscreens & XP display mode\n"
                "  • Enabled RK817 stereo speakers & Xbox One / Desktop controls\n"
                "  • Personalized your Windows XP account and picture\n\n"
                + ("Applying final settings & launching Windows XP..." if finishing else "Tap Finish on the bottom screen to start Windows XP!"),
                f_tah13, 560, line_h=20, shadow=(0, 51, 153),
            )
            draw_balloon(top, dt, "Press START for the Start Menu, HOME for Alt+Tab, or SELECT+HOME for Xbox One Controller mode!")

            db.text((18, 16), "Step 4 of 4  —  Ready to Start Windows XP", font=f_sub, fill=(255, 255, 255))
            db.rounded_rectangle((24, 70, 616, 398), radius=6, fill=(96, 128, 218), outline=(176, 200, 248))
            pn = PIC_NAMES[sel_pic]
            db.rounded_rectangle((42, 86, 96, 140), radius=4, fill=(255, 255, 255), outline=(255, 174, 48), width=2)
            if pn in pics:
                bot.paste(pics[pn].resize((48, 48), Image.Resampling.NEAREST), (45, 89))
            ui.draw_shadow_text(db, (112, 92), username or "RG DS User", f_sub, offset=(1, 1))
            db.text((112, 114), "Windows XP Professional SP3  •  Box64 0.4.5 + Win4Wine", font=f_tah11, fill=(224, 238, 255))
            db.line([(42, 152), (598, 152)], fill=(154, 182, 242))

            items = [
                ("Display Layout", "Unified 640x960 (Start Menu stretches up)" if unified_mode else "Split Dual 640x480"),
                ("Touch & Controls", "Dual Touch + Long-Press Right-Click + Xbox One Gamepad"),
                ("Audio Output", f"RK817 Stereo Speakers ({volume_pct}%) • XP Sounds Ready"),
                ("Network", f"Wi-Fi: {wifi_ssid}" if wifi_ssid else "Offline (configure anytime in XP tray)"),
                ("Logon", "Password + Touch Keyboard" if password else "Instant Auto-Login"),
            ]
            sy = 166
            for k, v in items:
                bot.paste(ico_done, (44, sy))
                db.text((70, sy + 1), f"{k}:", font=f_tah_b12, fill=(255, 255, 255))
                db.text((196, sy + 1), v[:48], font=f_tah, fill=(230, 242, 255))
                sy += 34
            foot_note = (
                "Note: Win4Wine bridge was built on-device in Stage 2 fallback mode."
                if fallback_note
                else "TITLE.WMA will stop cleanly as Windows XP starts up."
            )
            db.text((44, 362), foot_note, font=f_tah11, fill=(255, 232, 148))
            draw_footer(bot, db, not finishing, "Finish")

        win.blit_pair(top, bot)

    render()

    while True:
        for ev in win.poll_events(timeout=0.15):
            if ev[0] == "expose":
                render()
            elif ev[0] == "tap":
                _, x, y = ev
                by = y - 480
                if by < 0 or finishing:
                    continue

                # Footer Back / Next / Finish buttons
                if by >= 430:
                    if x < 120 and step > 0:
                        music.click()
                        step -= 1
                        wifi_typing = False
                        render()
                    elif x >= 510:
                        music.click()
                        if step < 3:
                            step += 1
                            wifi_typing = False
                            render()
                        else:
                            finishing = True
                            render()
                            music.stop()
                            finalize_system(username, password, PIC_NAMES[sel_pic], unified_mode)
                            # Hand off straight to LightDM (XP Welcome screen / desktop)!
                            subprocess.Popen(["systemctl", "start", "lightdm.service"])
                            return
                    continue

                if step == 0:
                    if ui.in_rect(x, by, (34, 100, 314, 190)):
                        music.click()
                        unified_mode = False
                        render()
                    elif ui.in_rect(x, by, (328, 100, 606, 190)):
                        music.click()
                        unified_mode = False
                        render()
                    elif ui.in_rect(x, by, (124, 248, 450, 286)):
                        volume_pct = max(0, min(100, int((x - 128) * 100 / (446 - 128))))
                        set_hw_volume(volume_pct)
                        render()
                    elif ui.in_rect(x, by, (462, 254, 604, 282)):
                        music.click()
                    elif ui.in_rect(x, by, (462, 300, 604, 328)):
                        music.toggle_mute()
                        render()

                elif step == 1:
                    if not wifi_typing:
                        if ui.in_rect(x, by, (24, 86, 616, 286)):
                            idx = (by - 92) // 36
                            if 0 <= idx < len(nets):
                                sel_net = idx
                                render()
                        elif ui.in_rect(x, by, (24, 304, 146, 336)):
                            wifi_status = "Scanning..."
                            render()
                            threading.Thread(target=bg_scan, daemon=True).start()
                        elif ui.in_rect(x, by, (474, 304, 616, 336)) and nets:
                            ssid, sec, _ = nets[sel_net]
                            if sec.lower() == "open":
                                r = subprocess.run(["nmcli", "dev", "wifi", "connect", ssid], capture_output=True)
                                if r.returncode == 0:
                                    wifi_ssid = ssid
                                    wifi_status = f"Connected to {ssid}!"
                                render()
                            else:
                                wifi_pw = ""
                                wifi_typing = True
                                render()
                    else:
                        if ui.in_rect(x, by, (24, 138, 136, 170)):
                            wifi_typing = False
                            render()
                        elif ui.in_rect(x, by, (486, 138, 616, 170)) and nets:
                            ssid = nets[sel_net][0]
                            r = subprocess.run(["nmcli", "dev", "wifi", "connect", ssid, "password", wifi_pw], capture_output=True)
                            if r.returncode == 0:
                                wifi_ssid = ssid
                                wifi_status = f"Connected to {ssid}!"
                            else:
                                wifi_status = "Failed — check passphrase."
                            wifi_typing = False
                            render()
                        else:
                            new_pw, act = kb.handle_tap(x, by, wifi_pw)
                            if act:
                                wifi_pw = new_pw
                                if act in ("enter", "done") and nets:
                                    ssid = nets[sel_net][0]
                                    r = subprocess.run(["nmcli", "dev", "wifi", "connect", ssid, "password", wifi_pw], capture_output=True)
                                    if r.returncode == 0:
                                        wifi_ssid = ssid
                                        wifi_status = f"Connected to {ssid}!"
                                    else:
                                        wifi_status = "Failed — check passphrase."
                                    wifi_typing = False
                                render()

                elif step == 2:
                    if ui.in_rect(x, by, (22, 76, 310, 112)):
                        active_field = "user"
                        render()
                    elif ui.in_rect(x, by, (330, 76, 618, 112)):
                        active_field = "pass"
                        render()
                    elif 132 <= by <= 196 and 22 <= x <= 360:
                        idx = (x - 22) // 68
                        if 0 <= idx < len(PIC_NAMES):
                            music.click()
                            sel_pic = idx
                            render()
                    else:
                        cur = username if active_field == "user" else password
                        new_v, act = kb.handle_tap(x, by, cur)
                        if act:
                            if active_field == "user":
                                username = new_v[:24]
                            else:
                                password = new_v[:32]
                            if act == "enter" and active_field == "user":
                                active_field = "pass"
                            render()


if __name__ == "__main__":
    main()
