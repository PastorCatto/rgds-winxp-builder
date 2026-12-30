#!/usr/bin/env python3
"""
Anbernic RG DS — Windows 7 Stage 2: Installing Windows
Top screen (640x480): Authentic 5-step Windows 7 checklist + green Aero progress bar.
Bottom screen (640x480): Genuine Windows 7 Setup artwork + basebrd.dll logo + Show details toggle.

Includes automatic Windows-XP/7-style rollback & retry safety if interrupted or failed.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from PIL import Image, ImageDraw

sys.path.insert(0, "/usr/local/sbin")
sys.path.insert(0, "/usr/local/lib/rgds")

from win7_setup_ui import (
    STATE_DIR, Win7DualWindow, get_font, load_cover_bg, draw_win7_logo, draw_setup_dialog,
    draw_win7_button, draw_aero_progress, draw_green_check, draw_blue_arrow, in_rect,
)

LOG_PATH = os.path.join(STATE_DIR, "stage2.log")
INPROG_MARKER = os.path.join(STATE_DIR, "stage2.in_progress")
DEFAULT_USER = "rgds"
USER_HOME = f"/home/{DEFAULT_USER}"
W4W_DIR = f"{USER_HOME}/win4wine"


def run_logged(cmd, env=None, cwd=None, on_line=None, as_user=None):
    if as_user:
        # Preserve TMPDIR through sudo so w4w uses on-disk temp instead of small /tmp tmpfs!
        env_prefix = [f"TMPDIR={env['TMPDIR']}"] if (env and "TMPDIR" in env) else []
        full_cmd = ["sudo", "-u", as_user, "-H"] + (["env"] + env_prefix if env_prefix else []) + cmd
    else:
        full_cmd = cmd
    with open(LOG_PATH, "a") as lf:
        lf.write(f"\n$ {' '.join(full_cmd)}\n")
        lf.flush()
        proc = subprocess.Popen(
            full_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, env=env, cwd=cwd,
        )
        for line in proc.stdout:
            lf.write(line)
            lf.flush()
            if on_line:
                on_line(line.rstrip())
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"Command failed (exit {rc}): {' '.join(cmd[:4])}")


def ensure_default_user():
    rc = subprocess.run(["id", DEFAULT_USER], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    if rc != 0:
        subprocess.run(["useradd", "-m", "-s", "/bin/bash", "-G", "sudo,audio,video,input,plugdev,netdev,render", DEFAULT_USER], check=True)
        subprocess.run(["chpasswd"], input=f"{DEFAULT_USER}:meow\n", text=True, check=True)


def install_power_bridge():
    """Ensure RK817 live battery & charger bridge (/usr/local/lib/librgds-power.so) is installed."""
    so_path = "/usr/local/lib/librgds-power.so"
    src_path = "/usr/local/src/librgds-power.c"
    if not os.path.exists(so_path) and os.path.exists(src_path) and shutil.which("gcc"):
        subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-o", so_path, src_path, "-ldl"], check=True)
    with open("/etc/rgds-mains-type", "w") as f:
        f.write("Mains\n")
    # Inject LD_PRELOAD into wine-box64 wrapper cleanly
    wine_wrap = os.path.join(W4W_DIR, ".local/wine-box64/bin/wine")
    if os.path.exists(wine_wrap) and os.path.exists(so_path):
        txt = open(wine_wrap).read()
        if "librgds-power.so" not in txt:
            lines = txt.splitlines()
            out = []
            injected = False
            for ln in lines:
                out.append(ln)
                if not injected and ln.startswith("#!"):
                    out.append('export LD_PRELOAD="/usr/local/lib/librgds-power.so${LD_PRELOAD:+:$LD_PRELOAD}"')
                    injected = True
            open(wine_wrap, "w").write("\n".join(out) + "\n")
            os.chmod(wine_wrap, 0o755)


def configure_win7_registry_and_session():
    """Apply verified RG DS dual-screen, Start Menu, Recycle Bin, and Aero Glass defaults."""
    wine_bin = os.path.join(W4W_DIR, ".local/wine-box64/bin/wine")
    prefix = os.path.join(W4W_DIR, ".local/prefix-win7")
    if os.path.exists(wine_bin) and os.path.isdir(prefix):
        env = os.environ.copy()
        env["WINEPREFIX"] = prefix
        env.pop("DISPLAY", None)
        env.pop("XAUTHORITY", None)
        reg_cmds = [
            ["reg", "add", r"HKCU\Software\Wine\X11 Driver", "/v", "UseXRandR", "/t", "REG_SZ", "/d", "Y", "/f"],
            # Compact Start Menu so the floating glass user profile picture fits cleanly on 480px bottom display
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "/v", "Start_MinMFU", "/t", "REG_DWORD", "/d", "4", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "/v", "Start_ShowMyGames", "/t", "REG_DWORD", "/d", "0", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "/v", "Start_ShowMyMusic", "/t", "REG_DWORD", "/d", "0", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "/v", "Start_ShowPrinters", "/t", "REG_DWORD", "/d", "0", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "/v", "Start_ShowSetProgramAccessAndDefaults", "/t", "REG_DWORD", "/d", "0", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "Composition", "/t", "REG_DWORD", "/d", "1", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "CompositionPolicy", "/t", "REG_DWORD", "/d", "2", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationOpaqueBlend", "/t", "REG_DWORD", "/d", "0", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationColor", "/t", "REG_DWORD", "/d", "0x6B74B8FC", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationAfterglow", "/t", "REG_DWORD", "/d", "0x6B74B8FC", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationColorBalance", "/t", "REG_DWORD", "/d", "42", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationAfterglowBalance", "/t", "REG_DWORD", "/d", "43", "/f"],
            ["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "ColorizationBlurBalance", "/t", "REG_DWORD", "/d", "29", "/f"],
        ]
        for rc_cmd in reg_cmds:
            subprocess.run(["sudo", "-u", DEFAULT_USER, "-H", "env", "-u", "DISPLAY", "-u", "XAUTHORITY",
                            f"WINEPREFIX={prefix}", wine_bin] + rc_cmd,
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Ensure default user profile picture exists for Start Menu floating UserPane
        pic_dir = os.path.join(prefix, "drive_c", "ProgramData", "Microsoft", "User Account Pictures")
        if os.path.exists(os.path.join(pic_dir, "user.bmp")):
            shutil.copy2(os.path.join(pic_dir, "user.bmp"), os.path.join(pic_dir, f"{DEFAULT_USER}.bmp"))
        # Remove any stale $RECYCLE.BIN missing user.wine.dacl so Win7 Explorer creates clean ones
        for rbin in (os.path.join(prefix, "drive_c", "$RECYCLE.BIN"), os.path.join(USER_HOME, "$RECYCLE.BIN")):
            if os.path.exists(rbin):
                shutil.rmtree(rbin, ignore_errors=True)

    # Write Win4Wine win7-session.json (native Aero Glass + Win7 shell + ARM64 Box64 readiness_timeout)
    session_cfg = {
        "prefix": prefix,
        "wine": wine_bin,
        "shell": "win7",
        "locale": "en_US.UTF-8",
        "aero_glass": True,
        "tear_free": True,
        "readiness_timeout": 120,
    }
    for cfg_dir in (os.path.join(USER_HOME, ".config/win4wine"), os.path.join(W4W_DIR, ".local/state")):
        os.makedirs(cfg_dir, exist_ok=True)
        for fname in ("win7-session.json", "session.json"):
            with open(os.path.join(cfg_dir, fname), "w") as f:
                json.dump(session_cfg, f, indent=2)
    subprocess.run(["chown", "-R", f"{DEFAULT_USER}:{DEFAULT_USER}", os.path.join(USER_HOME, ".config")], check=False)
    subprocess.run(["chown", "-R", f"{DEFAULT_USER}:{DEFAULT_USER}", os.path.join(W4W_DIR, ".local/state")], check=False)

    # Configure stacked 640x480 dual displays, 1:1 touch, LightDM greeter OSK, and win7-greeter!
    if os.path.exists("/usr/local/sbin/rgds-configure-displays.sh"):
        subprocess.run(["/usr/local/sbin/rgds-configure-displays.sh", "--primary", "bottom", "--session", "x11"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.makedirs("/etc/lightdm/lightdm.conf.d", exist_ok=True)
    with open("/etc/lightdm/lightdm.conf.d/96-rgds-win7.conf", "w") as f:
        f.write(
            "[Seat:*]\n"
            "greeter-session=win7-greeter\n"
            "user-session=windows7-shell\n"
        )


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    win = Win7DualWindow("Install Windows")

    steps = [
        "Copying Windows files",
        "Expanding Windows files",
        "Installing features",
        "Installing updates",
        "Completing installation",
    ]
    step_idx = 0
    expand_pct = 0
    total_pct = 4
    show_details = False
    log_tail = ["Starting Windows 7 installation..."]
    error_msg = None

    details_btn = (256, 480 + 412, 384, 480 + 446)
    retry_btn = (462, 370, 594, 400)

    def draw_ui():
        canvas = Image.new("RGBA", (640, 960), (0, 0, 0, 255))
        top = load_cover_bg(640, 480)
        ix0, iy0, ix1, iy1 = draw_setup_dialog(top, title="Install Windows", active_step=2)
        d = ImageDraw.Draw(top)

        d.text((ix0 + 22, iy0 + 16), "Installing Windows...", font=get_font(18, False), fill=(0, 51, 153, 255))
        d.text((ix0 + 22, iy0 + 44), "That's all the information we need right now. Your computer will restart",
               font=get_font(12, False), fill=(48, 56, 66, 255))
        d.text((ix0 + 22, iy0 + 61), "several times during installation.",
               font=get_font(12, False), fill=(48, 56, 66, 255))

        yy = iy0 + 98
        for i, label in enumerate(steps):
            if i == 1 and step_idx == 1:
                disp = f"{label} ({expand_pct}%)"
            elif i == 1 and step_idx > 1:
                disp = f"{label} (100%)"
            else:
                disp = label

            if i < step_idx:
                draw_green_check(top, ix0 + 36, yy + 2)
                d.text((ix0 + 62, yy), disp, font=get_font(13, False), fill=(36, 44, 54, 255))
            elif i == step_idx and not error_msg:
                draw_blue_arrow(top, ix0 + 36, yy + 2)
                d.text((ix0 + 62, yy), disp, font=get_font(13, True), fill=(12, 20, 30, 255))
            else:
                d.text((ix0 + 62, yy), disp, font=get_font(13, False), fill=(142, 148, 156, 255))
            yy += 34

        if error_msg:
            d.text((ix0 + 22, iy1 - 66), f"Installation interrupted: {error_msg[:62]}",
                   font=get_font(11, True), fill=(185, 36, 32, 255))
            draw_win7_button(top, retry_btn, "Retry Stage 2", primary=True)

        draw_aero_progress(top, (ix0 + 22, iy1 - 36, ix1 - 22, iy1 - 18), total_pct)

        # Bottom screen: official Setup background + real basebrd.dll white logo + Show details
        bot = load_cover_bg(640, 480)
        if show_details:
            ov = Image.new("RGBA", (640, 480), (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle([24, 24, 616, 396], radius=8, fill=(8, 22, 42, 210), outline=(140, 190, 235, 180), width=1)
            bot = Image.alpha_composite(bot, ov)
            bd = ImageDraw.Draw(bot)
            ty = 38
            for ln in log_tail[-18:]:
                bd.text((38, ty), ln[:76], font=get_font(11, False), fill=(220, 238, 252, 255))
                ty += 19
        else:
            draw_win7_logo(bot, 320, 235, dark_text=False, max_w=290, max_h=58)

        bd = ImageDraw.Draw(bot)
        dx0, dy0, dx1, dy1 = details_btn[0], details_btn[1] - 480, details_btn[2], details_btn[3] - 480
        bd.rounded_rectangle([dx0, dy0, dx1, dy1], radius=4, fill=(14, 52, 96, 195), outline=(210, 232, 250, 220), width=1)
        lbl = "Hide details" if show_details else "Show details"
        bb = bd.textbbox((0, 0), lbl, font=get_font(12, False))
        bd.text((dx0 + (dx1 - dx0 - (bb[2] - bb[0])) // 2, dy0 + 9), lbl, font=get_font(12, False), fill=(245, 250, 255, 255))

        canvas.paste(top, (0, 0))
        canvas.paste(bot, (0, 480))
        win.blit(canvas)

    def poll_details():
        nonlocal show_details
        ev = win.poll_event(0.0)
        if ev and ev[0] == "click" and in_rect(ev[1], ev[2], details_btn):
            show_details = not show_details
            draw_ui()

    def push_log(ln):
        nonlocal expand_pct, total_pct
        if ln:
            log_tail.append(ln)
            if len(log_tail) > 40:
                del log_tail[:-40]
            m = re.search(r"(\d{1,3})%", ln)
            if m and step_idx == 1:
                p = min(100, int(m.group(1)))
                if p > expand_pct:
                    expand_pct = p
                    total_pct = 15 + int(p * 0.55)
        poll_details()
        draw_ui()

    def run_install():
        nonlocal step_idx, expand_pct, total_pct, error_msg
        error_msg = None
        step_idx = 0
        expand_pct = 0
        total_pct = 5
        open(LOG_PATH, "w").write("=== RG DS Windows 7 Stage 2 Log ===\n")

        # Atomic rollback safety: NEVER keep a half-created/corrupt prefix!
        # Only consider prefix ready if BOTH w4w win7 create AND w4w win7 stage completed cleanly.
        assets_dir = os.path.join(W4W_DIR, ".local/assets-win7")
        prefix_dir = os.path.join(W4W_DIR, ".local/prefix-win7")
        assets_ready = os.path.exists(os.path.join(assets_dir, "media.json"))
        prefix_ready = (
            os.path.exists(os.path.join(prefix_dir, ".rgds-stage2-prefix-complete"))
            and os.path.exists(os.path.join(prefix_dir, "win7-shell.json"))
            and os.path.exists(os.path.join(prefix_dir, ".w7-registry-version"))
        )
        if os.path.exists(INPROG_MARKER) or (os.path.exists(prefix_dir) and not prefix_ready):
            if not assets_ready and os.path.exists(assets_dir):
                push_log("Detected incomplete extraction — rolling back partial assets...")
                shutil.rmtree(assets_dir, ignore_errors=True)
            if not prefix_ready and os.path.exists(prefix_dir):
                push_log("Detected incomplete/corrupt prefix — rolling back cleanly...")
                shutil.rmtree(prefix_dir, ignore_errors=True)
        open(INPROG_MARKER, "w").write(str(int(time.time())) + "\n")

        iso_path = open(os.path.join(STATE_DIR, "iso_path")).read().strip() if os.path.exists(os.path.join(STATE_DIR, "iso_path")) else ""
        if not iso_path or not os.path.exists(iso_path):
            raise RuntimeError("Windows 7 ISO path missing or inaccessible.")

        # Step 0: Copying Windows files
        draw_ui()
        ensure_default_user()
        push_log("Staging Win4Wine + native 32-bit ARGB Aero Wine 11.0...")
        os.makedirs(W4W_DIR, exist_ok=True)
        run_logged(["rsync", "-a", "/opt/rgds-xp/win4wine/", f"{W4W_DIR}/"], on_line=push_log)
        # Copy /etc/skel (.box64rc, retroarch, etc.) BEFORE running Box64/Wine!
        if os.path.isdir("/etc/skel"):
            run_logged(["rsync", "-a", "/etc/skel/", f"{USER_HOME}/"], on_line=push_log)
        run_logged(["chown", "-R", f"{DEFAULT_USER}:{DEFAULT_USER}", USER_HOME], on_line=push_log)
        total_pct = 15

        # Step 1: Expanding Windows files (0..100%) using on-disk TMPDIR (never /tmp tmpfs!)
        step_idx = 1
        draw_ui()
        w4w = os.path.join(W4W_DIR, ".local/bin/w4w")
        tmp_dir = os.path.join(W4W_DIR, ".local/tmp")
        if not assets_ready:
            os.makedirs(tmp_dir, exist_ok=True)
            subprocess.run(["chown", f"{DEFAULT_USER}:{DEFAULT_USER}", tmp_dir], check=False)
            disk_env = os.environ.copy()
            disk_env["TMPDIR"] = tmp_dir
            run_logged([w4w, "extract-win7", iso_path, assets_dir], cwd=W4W_DIR, env=disk_env, as_user=DEFAULT_USER, on_line=push_log)
            shutil.rmtree(tmp_dir, ignore_errors=True)
        else:
            push_log("Windows 7 files already extracted — continuing...")
        expand_pct = 100
        total_pct = 62
        # Extract genuine basebrd.dll logos + img0.jpg + oobe/background.bmp so bottom screen shows real logo!
        run_logged(["python3", "/usr/local/sbin/rgds-extract-win7-setup-assets.py", "--oobe", assets_dir], on_line=push_log)
        draw_ui()

        # Step 2: Installing features — battle-tested headless Box64+Wine prefix creation (ported from XP Stage 2!)
        step_idx = 2
        total_pct = 66
        draw_ui()
        if not prefix_ready:
            create_script = (
                "set -euo pipefail; "
                "cd \"$HOME/win4wine\" && "
                "rm -rf .local/wine-box64 .local/prefix-win7 .local/tmp && "
                "mkdir -p .local/tmp && "
                "scripts/box64-wine.sh .local/wine-install .local/wine-box64 --libs /usr/lib/box64-x86_64-linux-gnu && "
                "sed -i '2i export MALLOC_ARENA_MAX=2' .local/wine-box64/bin/wine .local/wine-box64/bin/wineserver && "
                "cp .local/wine-box64/bin/wine .local/wine-box64/bin/wine.real && "
                "cat > .local/wine-box64/bin/wine << 'WWRAP'\n"
                "#!/usr/bin/env bash\n"
                "if [ \"${RGDS_CREATE_CLEAN_H:-0}\" = \"1\" ]; then\n"
                "    export BOX64_DYNAREC_BIGBLOCK=0\n"
                "    export BOX64_DYNAREC_STRONGMEM=1\n"
                "fi\n"
                "\"$(dirname \"$0\")/wine.real\" \"$@\"\n"
                "rc=$?\n"
                "if [ \"${RGDS_CREATE_CLEAN_H:-0}\" = \"1\" ] && [ -d \"${WINEPREFIX:-}/dosdevices\" ]; then\n"
                "    rm -f \"${WINEPREFIX}/dosdevices/h::\" \"${WINEPREFIX}/dosdevices/H::\" 2>/dev/null || true\n"
                "    if [ \"$(readlink \"${WINEPREFIX}/dosdevices/h:\" 2>/dev/null || true)\" != \"$HOME\" ]; then\n"
                "        rm -f \"${WINEPREFIX}/dosdevices/h:\" \"${WINEPREFIX}/dosdevices/H:\" 2>/dev/null || true\n"
                "    fi\n"
                "fi\n"
                "exit $rc\n"
                "WWRAP\n"
                "chmod 755 .local/wine-box64/bin/wine && "
                "cp .local/wine-box64/bin/wineserver .local/wine-box64/bin/wineserver.real && "
                "cat > .local/wine-box64/bin/wineserver << 'WRAP'\n"
                "#!/usr/bin/env bash\n"
                "\"$(dirname \"$0\")/wineserver.real\" \"$@\"\n"
                "rc=$?\n"
                "if [ \"${RGDS_CREATE_CLEAN_H:-0}\" = \"1\" ] && [ -d \"${WINEPREFIX:-}/dosdevices\" ]; then\n"
                "    rm -f \"${WINEPREFIX}/dosdevices/h::\" \"${WINEPREFIX}/dosdevices/H::\" 2>/dev/null || true\n"
                "    if [ \"$(readlink \"${WINEPREFIX}/dosdevices/h:\" 2>/dev/null || true)\" != \"$HOME\" ]; then\n"
                "        rm -f \"${WINEPREFIX}/dosdevices/h:\" \"${WINEPREFIX}/dosdevices/H:\" 2>/dev/null || true\n"
                "    fi\n"
                "fi\n"
                "exit $rc\n"
                "WRAP\n"
                "chmod 755 .local/wine-box64/bin/wineserver && "
                "ok=0; "
                "for attempt in 1 2 3 4 5; do "
                "  WINEPREFIX=\"$HOME/win4wine/.local/prefix-win7\" .local/wine-box64/bin/wineserver.real -k 2>/dev/null || true; "
                "  rm -rf \"$HOME/win4wine/.local/prefix-win7\" && "
                "  if env -u DISPLAY -u XAUTHORITY TMPDIR=\"$HOME/win4wine/.local/tmp\" RGDS_CREATE_CLEAN_H=1 "
                "     \"$HOME/win4wine/.local/bin/w4w\" win7 create \"$HOME/win4wine/.local/assets-win7\" "
                "     \"$HOME/win4wine/.local/prefix-win7\" --home \"$HOME\" "
                "     --wine \"$HOME/win4wine/.local/wine-box64/bin/wine\"; then "
                "    ok=1; break; "
                "  fi; "
                "  echo \"w4w win7 create attempt $attempt failed, retrying cleanly...\"; "
                "  sleep 2; "
                "done; "
                "[ \"$ok\" = \"1\" ] && "
                "rm -f .local/prefix-win7/dosdevices/h:: .local/prefix-win7/dosdevices/H:: && "
                "ln -sfn \"$HOME\" .local/prefix-win7/dosdevices/h: && "
                "mv -f .local/wine-box64/bin/wine.real .local/wine-box64/bin/wine && "
                "mv -f .local/wine-box64/bin/wineserver.real .local/wine-box64/bin/wineserver && "
                "env -u DISPLAY -u XAUTHORITY \"$HOME/win4wine/.local/bin/w4w\" win7 stage \"$HOME/win4wine/.local/prefix-win7\" "
                "--wine \"$HOME/win4wine/.local/wine-box64/bin/wine\" && "
                "touch \"$HOME/win4wine/.local/prefix-win7/.rgds-stage2-prefix-complete\" && "
                "rm -rf .local/tmp"
            )
            run_logged(["su", "-", DEFAULT_USER, "-c", create_script], on_line=push_log)
        else:
            push_log("Windows 7 prefix already created — installing session & greeter...")
        total_pct = 80
        draw_ui()
        # Install LightDM windows7-shell session & win7-greeter system-wide (always pass HOME for set -u!)
        inst_env = os.environ.copy()
        inst_env["HOME"] = USER_HOME
        sess_install = os.path.join(W4W_DIR, "session/install.sh")
        if os.path.exists(sess_install):
            run_logged(["bash", sess_install, "--win7"], cwd=W4W_DIR, env=inst_env, on_line=push_log)
        greeter_install = os.path.join(W4W_DIR, "greeter/install.sh")
        if os.path.exists(greeter_install):
            run_logged(["bash", greeter_install, "--win7", assets_dir, "windows7-shell"], cwd=W4W_DIR, env=inst_env, on_line=push_log)
        install_power_bridge()
        configure_win7_registry_and_session()
        total_pct = 88

        # Step 3: Installing updates
        step_idx = 3
        draw_ui()
        if os.path.exists("/usr/local/sbin/rgds-setup-desktop-browser.sh"):
            run_logged(["/usr/local/sbin/rgds-setup-desktop-browser.sh", DEFAULT_USER], on_line=push_log)
        subprocess.run(["amixer", "sset", "Master", "50%", "unmute"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        total_pct = 94

        # Step 4: Completing installation
        step_idx = 4
        draw_ui()
        if os.path.exists(INPROG_MARKER):
            os.unlink(INPROG_MARKER)
        with open(os.path.join(STATE_DIR, "state"), "w") as f:
            f.write("stage3\n")
        total_pct = 100
        draw_ui()
        subprocess.run(["sync"])
        time.sleep(1.2)
        subprocess.run(["systemctl", "reboot"])
        sys.exit(0)

    while True:
        try:
            run_install()
        except Exception as e:
            error_msg = str(e)
            log_tail.append(f"ERROR: {error_msg}")
            draw_ui()
            while True:
                ev = win.poll_event(0.1)
                if not ev:
                    continue
                if ev[0] == "click":
                    if in_rect(ev[1], ev[2], details_btn):
                        show_details = not show_details
                        draw_ui()
                    elif in_rect(ev[1], ev[2], retry_btn):
                        break
                elif ev[0] == "key" and ev[1] == "Return":
                    break


if __name__ == "__main__":
    main()
