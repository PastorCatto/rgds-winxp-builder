#!/usr/bin/env python3
"""
Stage 2 of 3 — Authentic Dual-Screen Windows XP GUI Setup (WINNTBBU.DLL).

Runs on Boot 2 right after the native 640x480 Windows XP Professional Plymouth boot screen:
  - Top screen: Rotating authentic XP Setup billboards + Windows XP logo + animated 5 pulsing green dots.
  - Bottom screen: 5-step left sidebar (real bmp_104/109/105 icons), time remaining, segmented green XP
    progress bar, AND interactive Luna Network Settings (Wi-Fi via nmcli + touch keyboard) dialog.
  - Background worker: Extracts XP files, creates Box64+Win4Wine prefix (headless wineboot workaround),
    configures dual displays, ALSA audio, the Wayland session, RetroArch, xfce4-terminal, and verifies integrity.
  - Advances /var/lib/rgds-setup/state -> "stage3" and performs a clean `sync && sync && systemctl reboot`.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import threading
import time
from PIL import Image, ImageDraw

_spec = importlib.util.spec_from_file_location("rgds_ui_common", "/usr/local/sbin/rgds-ui-common.py")
ui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui)

ASSETS = "/var/lib/rgds-setup/xp-assets"
STATE_FILE = "/var/lib/rgds-setup/state"
ISO_PATH = "/opt/rgds-xp/WindowsXPSP3.iso"
SETUP_USER = "rgds"

BILLBOARDS = [
    (
        "An exciting new look",
        "Windows XP Professional sports a visual design that combines a sleek look, clean lines, "
        "and appealing colors with a task-oriented design and exceptionally streamlined navigation.\n\n"
        "The Start menu stretches seamlessly from the bottom taskbar up onto the top display of "
        "your dual-screen handheld.",
    ),
    (
        "Dual-screen touch & handheld controls",
        "Both 640x480 touchscreens are calibrated independently for 1:1 accuracy, with long-press "
        "right-click support and a bottom-screen touch keyboard at logon.\n\n"
        "RetroArch and games automatically switch your controls into a unified Microsoft Xbox One "
        "controller and restore desktop shortcuts when you exit.",
    ),
    (
        "Real Box64 + Win4Wine on ARM64",
        "Genuine Windows XP SP3 system files extracted from your own ISO run over Box64 Dynarec "
        "and Linux kernel ntsync with tuned zstd zram so memory stays under 1 GiB.\n\n"
        "Internal RK817 stereo speakers and NetworkManager Wi-Fi integrate directly into the XP "
        "notification area.",
    ),
    (
        "Nearly ready for your first login",
        "Setup is configuring the Windows XP shell, Luna theme, audio drivers, and Start menu "
        "applications.\n\n"
        "Once complete, your RG DS will restart cleanly into the official Windows XP Out-of-Box "
        "Experience to personalize your account.",
    ),
]


def scan_wifi():
    try:
        out = subprocess.check_output(
            ["nmcli", "-t", "-f", "SSID,SECURITY,SIGNAL", "dev", "wifi", "list", "--rescan", "yes"],
            stderr=subprocess.DEVNULL, text=True, timeout=10,
        )
        seen = {}
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) < 3:
                continue
            ssid = parts[0].strip()
            sec = parts[1].strip() or "Open"
            sig = int(parts[2]) if parts[2].isdigit() else 0
            if ssid and (ssid not in seen or sig > seen[ssid][1]):
                seen[ssid] = (sec, sig)
        return sorted([(k, v[0], v[1]) for k, v in seen.items()], key=lambda x: -x[2])[:6]
    except Exception:
        return []


def current_wifi_ssid():
    try:
        out = subprocess.check_output(
            ["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"],
            stderr=subprocess.DEVNULL, text=True, timeout=4,
        )
        for line in out.splitlines():
            if line.startswith("yes:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def main():
    win = ui.DualScreenWindow("RG DS Stage 2 — Windows XP Professional Setup")

    f_title = ui.load_xp_font(ASSETS, "framd.ttf", 26)
    f_tah_b = ui.load_xp_font(ASSETS, "tahomabd.ttf", 13)
    f_tah_b12 = ui.load_xp_font(ASSETS, "tahomabd.ttf", 12)
    f_tah_b15 = ui.load_xp_font(ASSETS, "tahomabd.ttf", 15)
    f_tah = ui.load_xp_font(ASSETS, "tahoma.ttf", 12)
    f_tah11 = ui.load_xp_font(ASSETS, "tahoma.ttf", 11)
    f_tah13 = ui.load_xp_font(ASSETS, "tahoma.ttf", 13)
    f_key = ui.load_xp_font(ASSETS, "tahomabd.ttf", 14)

    bbu_dir = os.path.join(ASSETS, "winntbbu")
    bbu_bg = Image.open(os.path.join(bbu_dir, "bmp_103.png")).convert("RGB")
    bbu_right = bbu_bg.crop((294, 0, 1024, 768)).resize((640, 480), Image.Resampling.LANCZOS)
    bbu_bot_bg = bbu_bg.resize((640, 480), Image.Resampling.LANCZOS)
    bbu_logo = Image.open(os.path.join(bbu_dir, "bmp_102.png")).convert("RGB")
    ico_done = Image.open(os.path.join(bbu_dir, "bmp_104.png")).convert("RGB")
    ico_pend = Image.open(os.path.join(bbu_dir, "bmp_105.png")).convert("RGB")
    ico_curr = Image.open(os.path.join(bbu_dir, "bmp_109.png")).convert("RGB")
    dots = [Image.open(os.path.join(bbu_dir, f"bmp_{i}.png")).convert("RGB") for i in (185, 186, 187, 188)]

    kb = ui.TouchKeyboard(y_top=226, y_bot=436, font_key=f_key, font_mod=f_tah_b12)

    # Shared state
    lock = threading.Lock()
    step_idx = 2          # 0..4 (2 = Preparing, 3 = Installing Windows, 4 = Finalizing)
    progress = 0.06
    prog_ceiling = 0.10
    eta_mins = 28
    status_line = "Preparing Win4Wine + Box64 environment..."
    footer_file = "Initializing..."
    step_started = time.monotonic()
    install_done = False
    install_error = ""
    restarting_msg = ""
    reboot_at = None

    # Wi-Fi dialog state: "wifi_list" | "wifi_pw" | "hidden"
    connected_ssid = current_wifi_ssid()
    dlg_mode = "hidden" if connected_ssid else "wifi_list"
    networks = []
    sel_net = 0
    wifi_pw = ""
    wifi_msg = f"Connected to {connected_ssid}" if connected_ssid else "Scanning Wi-Fi networks..."

    def bg_wifi_scan():
        nonlocal networks, wifi_msg
        res = scan_wifi()
        with lock:
            networks = res
            wifi_msg = "Select a network and tap Connect, or tap Skip." if res else "No Wi-Fi found. Tap Skip for offline setup."

    if dlg_mode == "wifi_list":
        threading.Thread(target=bg_wifi_scan, daemon=True).start()

    def connect_wifi(ssid, pw):
        nonlocal wifi_msg, connected_ssid, dlg_mode
        with lock:
            wifi_msg = f"Connecting to {ssid}..."
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if pw:
            cmd += ["password", pw]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        with lock:
            if r.returncode == 0:
                connected_ssid = ssid
                wifi_msg = f"Connected to {ssid}!"
                dlg_mode = "hidden"
            else:
                wifi_msg = "Connection failed — check password or tap Skip."
                dlg_mode = "wifi_list"

    def set_prog(s_idx, frac, eta, msg, fn="", ceiling=None):
        nonlocal step_idx, progress, prog_ceiling, eta_mins, status_line, footer_file, step_started
        with lock:
            step_idx = s_idx
            progress = max(progress, frac) if frac < 0.99 else frac
            prog_ceiling = ceiling if ceiling is not None else min(0.95, progress + 0.08)
            eta_mins = eta
            status_line = msg
            if fn:
                footer_file = fn
            step_started = time.monotonic()

    IN_PROGRESS_FLAG = "/var/lib/rgds-setup/stage2.in_progress"
    ERROR_LOG = "/var/lib/rgds-setup/stage2-last-error.log"

    def rollback_stage2_state(home_dir):
        """Cleanly roll back any partial/interrupted Stage 2 artifacts (Windows XP 'Setup is being restarted...')."""
        local_dir = os.path.join(home_dir, "win4wine", ".local")
        for sub in ("assets", "tmp", "wine-box64", "shells", "shared", "prefix"):
            shutil.rmtree(os.path.join(local_dir, sub), ignore_errors=True)
        for fn in ("prefix.log", "prefix-win7.log", "prefix-win2k.log", "prefix-reactos.log"):
            p = os.path.join(local_dir, fn)
            if os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass
        for p in ("/etc/lightdm/lightdm.conf.d/95-xp-greeter.conf", "/etc/lightdm/lightdm.conf.d/50-rgds-displays.conf"):
            if os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass
        subprocess.run(["sync"], check=False)

    def run_stage2_worker(force_rollback=False):
        nonlocal install_done, install_error, restarting_msg, reboot_at, step_idx, progress, prog_ceiling, eta_mins
        sudoers_tmp = "/etc/sudoers.d/99-rgds-stage2-tmp"
        home_dir = f"/home/{SETUP_USER}"
        dest = os.path.join(home_dir, "win4wine")
        try:
            # 0. Windows XP-style crash/interrupt detection & clean Stage 2 rollback!
            has_partial = any(
                os.path.exists(os.path.join(dest, ".local", sub))
                for sub in ("assets", "shells", "shared", "wine-box64")
            )
            if force_rollback or os.path.exists(IN_PROGRESS_FLAG) or has_partial:
                with lock:
                    install_error = ""
                    install_done = False
                    step_idx = 2
                    progress = 0.04
                    prog_ceiling = 0.08
                    eta_mins = 28
                    restarting_msg = (
                        "Setup is being restarted...\n\n"
                        "A previous Windows XP Setup attempt was interrupted or did not complete cleanly.\n\n"
                        "Rolling back incomplete installation files and restarting Stage 2 from the beginning..."
                    )
                set_prog(2, 0.04, 28, "Rolling back interrupted setup...", "Setup is being restarted...")
                rollback_stage2_state(home_dir)
                time.sleep(2.5)
                with lock:
                    restarting_msg = ""

            os.makedirs(os.path.dirname(IN_PROGRESS_FLAG), exist_ok=True)
            with open(IN_PROGRESS_FLAG, "w") as f:
                f.write(f"started={int(time.time())}\n")

            # 1. Ensure setup user exists with hardware groups
            set_prog(2, 0.10, 28, "Creating desktop user account...", "useradd")
            if subprocess.run(["id", SETUP_USER], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
                subprocess.run(
                    ["useradd", "-m", "-s", "/bin/bash",
                     "-G", "sudo,netdev,audio,video,input,plugdev,render", SETUP_USER],
                    check=True,
                )
                subprocess.run(["chpasswd"], input=f"{SETUP_USER}:meow\n", text=True, check=True)
            with open(sudoers_tmp, "w") as f:
                f.write(f"{SETUP_USER} ALL=(ALL) NOPASSWD: ALL\n")
            os.chmod(sudoers_tmp, 0o440)

            # 2. Sync pre-staged win4wine (includes prebuilt open-source .local/bridge + Wine 11 + w4w!)
            set_prog(2, 0.22, 26, "Copying Box64 + Wine + prebuilt bridge...", "win4wine/.local")
            os.makedirs(dest, exist_ok=True)
            subprocess.run(["rsync", "-a", "/opt/rgds-xp/win4wine/", dest + "/"], check=True)
            # Copy skeleton configs (.box64rc, retroarch, xfce4-terminal)
            if os.path.isdir("/etc/skel"):
                subprocess.run(["rsync", "-a", "/etc/skel/", home_dir + "/"], check=False)
            subprocess.run(["chown", "-R", f"{SETUP_USER}:{SETUP_USER}", home_dir], check=True)

            # 3. Extract XP assets from user ISO into win4wine/.local/assets
            set_prog(3, 0.28, 25, "Extracting Windows XP SP3 system files...", "w4w extract", ceiling=0.38)
            env_user = os.environ.copy()
            env_user["HOME"] = home_dir
            env_user["USER"] = SETUP_USER
            env_user.pop("DISPLAY", None)

            def run_as_user(cmd_str, parse_setup_milestones=False):
                proc = subprocess.Popen(
                    ["su", "-", SETUP_USER, "-c", cmd_str],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                )
                tail = []
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.strip()
                    if not line:
                        continue
                    # Skip noisy Wine wineserver shutdown registry dumps so real errors stay visible
                    if "Key flags=" not in line:
                        tail.append(line)
                        if len(tail) > 20:
                            tail.pop(0)
                    if parse_setup_milestones:
                        low = line.lower()
                        if "installing what building needs" in low:
                            set_prog(3, 0.64, 24, "Fallback: installing build tools (Wi-Fi)...", "apt-get build deps", ceiling=0.70)
                        elif "building .local/bridge" in low:
                            set_prog(3, 0.70, 20, "Fallback: compiling Win4Wine bridge on-device...", "bridge-wm/build.sh", ceiling=0.78)
                        elif "theme:" in low:
                            set_prog(3, 0.79, 14, "Applying Windows XP Luna theme & Start menu...", "Luna theme", ceiling=0.82)
                        elif "adding the xp explorer additions" in low:
                            set_prog(3, 0.82, 12, "Installing XP tray, sounds & IE6/WMP...", "xp-additions.sh", ceiling=0.86)
                        elif "preparing the shell" in low:
                            set_prog(3, 0.86, 4, "Staging Windows XP shell...", "w4w stage", ceiling=0.89)
                        elif "greeter" in low and ("install" in low or "lightdm" in low):
                            set_prog(3, 0.89, 2, "Installing Windows XP Welcome greeter...", "xp-greeter", ceiling=0.91)
                rc = proc.wait()
                if rc != 0:
                    raise RuntimeError(f"Step failed ({rc}): {' | '.join(tail)[-240:]}")

            run_as_user(
                f"cd ~/win4wine && rm -rf .local/assets .local/tmp && mkdir -p .local/tmp && "
                f"TMPDIR=$HOME/win4wine/.local/tmp .local/bin/w4w extract '{ISO_PATH}' .local/assets"
            )

            # 4. Build box64-wine wrapper & create XP template prefix HEADLESS (avoids Xvfb wineboot SIGKILL!)
            #    Also clear any auto-mapped dosdevices/h: & h:: created by Wine mountmgr (from /boot or stock
            #    eMMC partitions) right after `wineserver -w` finishes (when mountmgr has exited) so `w4w create`
            #    can symlink dosdevices/h: -> $HOME without EEXIST (errno 17), and mountmgr won't reclaim H:!
            #    Keep ~/.box64rc active & retry up to 3x on intermittent Box64/wineboot ARM64 init races.
            set_prog(3, 0.40, 22, "Creating Windows XP Wine prefix & registry...", "w4w create", ceiling=0.62)
            run_as_user(
                "cd ~/win4wine && "
                "rm -rf .local/wine-box64 .local/shells/xp .local/shared && "
                "scripts/box64-wine.sh .local/wine-install .local/wine-box64 --libs /usr/lib/box64-x86_64-linux-gnu && "
                "sed -i '2i export MALLOC_ARENA_MAX=2' .local/wine-box64/bin/wine .local/wine-box64/bin/wineserver && "
                "/usr/local/sbin/rgds-power-hook.sh .local/wine-box64/bin/wine && "
                "cp .local/wine-box64/bin/wineserver .local/wine-box64/bin/wineserver.real && "
                "cat > .local/wine-box64/bin/wineserver << 'WRAP'\n"
                "#!/usr/bin/env bash\n"
                "if [ \"${RGDS_CREATE_CLEAN_H:-0}\" != \"1\" ] || [ \"${1:-}\" != \"-w\" ]; then\n"
                "    exec \"$(dirname \"$0\")/wineserver.real\" \"$@\"\n"
                "fi\n"
                "\"$(dirname \"$0\")/wineserver.real\" \"$@\"\n"
                "rc=$?\n"
                "if [ -d \"${WINEPREFIX:-}/dosdevices\" ]; then\n"
                "    rm -f \"${WINEPREFIX}/dosdevices/h::\" \"${WINEPREFIX}/dosdevices/H::\" 2>/dev/null || true\n"
                "    if [ \"$(readlink \"${WINEPREFIX}/dosdevices/h:\" 2>/dev/null || true)\" != \"$HOME\" ]; then\n"
                "        rm -f \"${WINEPREFIX}/dosdevices/h:\" \"${WINEPREFIX}/dosdevices/H:\" 2>/dev/null || true\n"
                "    fi\n"
                "fi\n"
                "exit $rc\n"
                "WRAP\n"
                "chmod 755 .local/wine-box64/bin/wineserver && "
                "ok=0; "
                "for attempt in 1 2 3; do "
                "  rm -rf \"$HOME/win4wine/.local/shells/xp\" && "
                "  if env -u DISPLAY -u XAUTHORITY RGDS_CREATE_CLEAN_H=1 "
                "     \"$HOME/win4wine/.local/bin/w4w\" create \"$HOME/win4wine/.local/assets\" "
                "     \"$HOME/win4wine/.local/shells/xp\" --home \"$HOME\" "
                "     --wine \"$HOME/win4wine/.local/wine-box64/bin/wine\"; then "
                "    ok=1; break; "
                "  fi; "
                "  echo \"w4w create attempt $attempt failed, retrying cleanly...\"; "
                "  sleep 2; "
                "done; "
                "[ \"$ok\" = \"1\" ] && "
                "rm -f .local/shells/xp/dosdevices/h:: .local/shells/xp/dosdevices/H:: && "
                "ln -sfn \"$HOME\" .local/shells/xp/dosdevices/h: && "
                "mv -f .local/wine-box64/bin/wineserver.real .local/wine-box64/bin/wineserver && "
                "touch .local/shells/xp/.theme-pending"
            )

            # 5. Finish win4wine setup.sh (themes, XP shell, greeter, session)
            #    Patch setup.sh so it honors prebuilt .local/bin/w4w and prebuilt .local/bridge without
            #    requiring .git/ or installing golang-go / 1.7 GB of compilers (100% offline fast path!).
            #    Fallback: if prebuilt bridge fails ldd verification or setup.sh errors, run apt-get update,
            #    adjust ETA, notify the user on-screen + in Stage 3 OOBE, and rebuild bridge from source!
            fallback_flag = "/var/lib/rgds-setup/stage2-fallback.txt"
            if os.path.exists(fallback_flag):
                os.unlink(fallback_flag)

            setup_sh = os.path.join(dest, "scripts", "setup.sh")
            if os.path.exists(setup_sh):
                txt = open(setup_sh, "r").read()
                txt = txt.replace(
                    "if ! w4w_release; then",
                    "if [[ -x $w4w ]]; then\n    printf 'w4w: using prebuilt %s\\n' \"$w4w\"\nelif ! w4w_release; then",
                )
                txt = txt.replace(
                    'bridge_state=$("$root/bridge-wm/build.sh" --state) || bridge_state=',
                    'bridge_state=${RGDS_BRIDGE_STATE:-$("$root/bridge-wm/build.sh" --state 2>/dev/null || true)}',
                )
                with open(setup_sh, "w") as sf:
                    sf.write(txt)
                os.chmod(setup_sh, 0o755)

            set_prog(3, 0.64, 16, "Installing XP Luna shell & Welcome greeter...", "scripts/setup.sh", ceiling=0.88)
            bridge_ok = subprocess.run(
                [
                    "su", "-", SETUP_USER, "-c",
                    "cd ~/win4wine && [ -x .local/bridge/xp-greeter ] && "
                    "for f in .local/bridge/*; do "
                    "  head -c 4 \"$f\" 2>/dev/null | grep -q $'\\x7fELF' || continue; "
                    "  ldd -r \"$f\" 2>&1 | grep -qE 'not found|undefined symbol' && exit 1; "
                    "done && echo rgds-prebuilt > .local/bridge/win4wine-sources",
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ).returncode == 0

            used_fallback = False
            if bridge_ok:
                try:
                    run_as_user(
                        f"cd ~/win4wine && RGDS_BRIDGE_STATE=rgds-prebuilt RGDS_PREBUILT_LABWC=1 "
                        f"scripts/setup.sh --shell xp --media '{ISO_PATH}' "
                        "--wine-install .local/wine-box64 --greeter --wayland --dpi 96 --jobs 2 --box64-libs /usr/lib/box64-x86_64-linux-gnu",
                        parse_setup_milestones=True,
                    )
                except Exception:
                    used_fallback = True
            else:
                used_fallback = True

            if used_fallback:
                set_prog(
                    3, 0.63, 26,
                    "Prebuilt bridge fallback: compiling on-device...",
                    "bridge-wm/build.sh",
                    ceiling=0.78,
                )
                with open(fallback_flag, "w") as ff:
                    ff.write("Setup automatically rebuilt the Win4Wine bridge from source on-device during Stage 2.\n")
                run_as_user(
                    f"cd ~/win4wine && rm -f .local/bridge/win4wine-sources && "
                    f"sudo apt-get update && "
                    f"scripts/setup.sh --shell xp --media '{ISO_PATH}' "
                    "--wine-install .local/wine-box64 --greeter --wayland --dpi 96 --jobs 2 --box64-libs /usr/lib/box64-x86_64-linux-gnu",
                    parse_setup_milestones=True,
                )

            # 6. Apply RG DS settings (ALSA audio) and set up the displays for the Wayland session
            set_prog(4, 0.91, 1, "Configuring dual touch, 640x960 & RK817 audio...", "rgds-configure-displays", ceiling=0.95)
            run_as_user(
                'for PFX in ~/win4wine/.local/shared ~/win4wine/.local/shells/xp; do '
                '  [ -d "$PFX" ] || continue; '
                '  env -u DISPLAY WINEPREFIX="$PFX" ~/win4wine/.local/wine-box64/bin/wine reg add "HKCU\\\\Software\\\\Wine\\\\Drivers" /v Audio /t REG_SZ /d alsa /f >/dev/null 2>&1 || true; '
                'done && /usr/local/sbin/rgds-configure-displays.sh --primary bottom --session wayland'
            )

            # Windows Update (Debian's and Armbian's updates) in XP's Start menu
            try:
                run_as_user("/usr/local/sbin/rgds-xp-shortcuts.sh")
            except RuntimeError as ex:   # the system is usable without the shortcut
                print(ex, flush=True)

            # Install prebuilt patched xp-greeter (from bridge) cleanly to /usr/local/libexec/
            if os.path.exists(f"{dest}/.local/bridge/xp-greeter"):
                shutil.copy2(f"{dest}/.local/bridge/xp-greeter", "/usr/local/libexec/win4wine-xp-greeter")
                os.chmod("/usr/local/libexec/win4wine-xp-greeter", 0o755)

            # 7. Verify critical files exist on disk before advancing state
            set_prog(4, 0.96, 0, "Verifying installed files & flushing disks...", "verify + sync")
            for req in (
                f"{dest}/.local/wine-install/lib/wine/x86_64-unix/ntdll.so",
                f"{dest}/.local/shells/xp/drive_c/xp/xp-explorer.exe",
                f"{dest}/.local/labwc-install/bin/labwc",
                "/usr/share/wayland-sessions/xp-shell-wayland.desktop",
                "/usr/local/libexec/win4wine-xp-greeter",
            ):
                if not os.path.exists(req):
                    raise RuntimeError(f"Verification failed: missing {req}")

            with open(STATE_FILE, "w") as f:
                f.write("stage3\n")
            if os.path.exists(IN_PROGRESS_FLAG):
                os.unlink(IN_PROGRESS_FLAG)
            subprocess.run(["sync"], check=False)
            subprocess.run(["sync"], check=False)

            with lock:
                step_idx = 5
                progress = 1.0
                eta_mins = 0
                status_line = "Setup complete! Restarting into Windows XP OOBE..."
                footer_file = "sync OK"
                install_done = True
                reboot_at = time.monotonic() + 5.0
        except Exception as ex:
            try:
                with open(ERROR_LOG, "w") as ef:
                    ef.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {ex}\n")
            except OSError:
                pass
            with lock:
                restarting_msg = ""
                install_error = str(ex)
        finally:
            if os.path.exists(sudoers_tmp):
                os.unlink(sudoers_tmp)

    threading.Thread(target=run_stage2_worker, daemon=True).start()

    start_t = time.monotonic()
    dot_phase = 0
    last_draw = 0.0

    def render():
        with lock:
            s_idx = step_idx
            s_elapsed = int(time.monotonic() - step_started)
            done = install_done
            err = install_error
            rst = restarting_msg
            # Smoothly creep progress toward the current step's ceiling during long steps
            if not done and not err and progress < prog_ceiling:
                span = prog_ceiling - progress
                prog = min(prog_ceiling, progress + span * (1.0 - (0.992 ** max(0, s_elapsed))))
            else:
                prog = progress
            eta = max(1, eta_mins - (s_elapsed // 60)) if (not done and not err and eta_mins > 1) else eta_mins
            sline = status_line
            ffile = footer_file
            dmode = dlg_mode
            nets = list(networks)
            snet = sel_net
            pw = wifi_pw
            wmsg = wifi_msg
            r_at = reboot_at

        elapsed = time.monotonic() - start_t
        bb_title, bb_body = BILLBOARDS[int(elapsed // 10) % len(BILLBOARDS)]

        # --- TOP SCREEN: Authentic WINNTBBU.DLL Billboard + 5 Pulsing Green Dots ---
        top = bbu_right.copy()
        dt = ImageDraw.Draw(top)
        top.paste(bbu_logo.resize((156, 37), Image.Resampling.LANCZOS), (14, 0))
        ui.draw_shadow_text(dt, (44, 82), bb_title, f_title, fill=(255, 255, 255), shadow=(28, 58, 140))
        ui.draw_wrapped(dt, (44, 128), bb_body, f_tah13, 548, fill=(240, 246, 255), line_h=20, shadow=(34, 62, 146))
        dt.text((16, 452), "Windows XP Professional Setup  •  Anbernic RG DS Dual-Screen Edition", font=f_tah11, fill=(195, 214, 255))
        for i in range(5):
            lvl = (i + dot_phase) % 4
            top.paste(dots[lvl], (544 + i * 16, 455))

        # --- BOTTOM SCREEN: Left Sidebar + Progress + Optional Luna Wi-Fi Dialog ---
        bot = bbu_bot_bg.copy()
        db = ImageDraw.Draw(bot)
        bot.paste(bbu_logo.resize((142, 34), Image.Resampling.LANCZOS), (12, 1))

        labels = [
            "Collecting information",
            "Dynamic Update",
            "Preparing installation",
            "Installing Windows",
            "Finalizing installation",
        ]
        sy = 68
        for i, lbl in enumerate(labels):
            ico = ico_done if i < s_idx else (ico_curr if i == s_idx else ico_pend)
            bot.paste(ico, (14, sy))
            col = (255, 214, 92) if i == s_idx else (225, 236, 255)
            db.text((38, sy + 2), lbl, font=f_tah_b12 if i == s_idx else f_tah, fill=col)
            sy += 30

        db.text((14, 236), "Setup will complete in\napproximately:", font=f_tah11, fill=(215, 228, 255))
        db.text((14, 268), f"{max(1, eta)} minutes" if not done else "Restarting...", font=f_tah_b15, fill=(255, 255, 255))
        db.text((14, 304), sline[:25], font=f_tah11, fill=(230, 240, 255))

        # Segmented green XP progress bar
        pb = (14, 326, 166, 344)
        db.rectangle(pb, fill=(255, 255, 255), outline=(104, 104, 104))
        db.rectangle((pb[0] + 1, pb[1] + 1, pb[2] - 1, pb[3] - 1), fill=(252, 252, 252), outline=(190, 190, 190))
        fill_w = int((pb[2] - pb[0] - 8) * prog)
        for bx in range(pb[0] + 4, pb[0] + 4 + fill_w, 10):
            ex = min(bx + 7, pb[2] - 4)
            if ex > bx:
                db.rectangle((bx, pb[1] + 3, ex, pb[3] - 3), fill=(56, 206, 56))
                db.line([(bx, pb[1] + 4), (ex, pb[1] + 4)], fill=(140, 242, 140))

        # Right area: Restarting Rollback, Error, Reboot Countdown, Wi-Fi Dialog, or Clean Status Card
        if rst:
            dlg = (192, 92, 624, 354)
            db.rectangle((dlg[0] + 4, dlg[1] + 4, dlg[2] + 4, dlg[3] + 4), fill=(36, 56, 128))
            db.rounded_rectangle(dlg, radius=6, fill=(236, 233, 216), outline=(0, 84, 227), width=2)
            db.rounded_rectangle((dlg[0], dlg[1], dlg[2], dlg[1] + 26), radius=5, fill=(0, 88, 230))
            db.text((dlg[0] + 10, dlg[1] + 6), "Windows XP Professional Setup", font=f_tah_b12, fill=(255, 255, 255))
            ui.draw_wrapped(db, (dlg[0] + 18, dlg[1] + 46), rst, f_tah, 396, fill=(0, 0, 0), line_h=18)
        elif err:
            dlg = (192, 74, 624, 396)
            db.rounded_rectangle(dlg, radius=6, fill=(236, 233, 216), outline=(180, 30, 30), width=2)
            db.rounded_rectangle((dlg[0], dlg[1], dlg[2], dlg[1] + 26), radius=5, fill=(180, 30, 30))
            db.text((dlg[0] + 10, dlg[1] + 6), "Setup Error", font=f_tah_b12, fill=(255, 255, 255))
            ui.draw_wrapped(db, (dlg[0] + 16, dlg[1] + 42), err, f_tah11, 396, fill=(0, 0, 0), line_h=16)
            ui.draw_xp_button(db, (dlg[0] + 16, dlg[3] - 38, dlg[0] + 150, dlg[3] - 12), "Retry Setup", f_tah11, primary=True)
            ui.draw_xp_button(db, (dlg[2] - 110, dlg[3] - 38, dlg[2] - 14, dlg[3] - 12), "Reboot", f_tah11)
        elif done:
            dlg = (192, 106, 624, 360)
            db.rounded_rectangle(dlg, radius=6, fill=(236, 233, 216), outline=(0, 84, 227), width=2)
            db.rounded_rectangle((dlg[0], dlg[1], dlg[2], dlg[1] + 26), radius=5, fill=(0, 88, 230))
            db.text((dlg[0] + 10, dlg[1] + 6), "Windows XP Setup — Restarting", font=f_tah_b12, fill=(255, 255, 255))
            rem = max(0, int((r_at or 0) - time.monotonic()))
            ui.draw_wrapped(
                db, (dlg[0] + 18, dlg[1] + 46),
                f"Stage 2 installation is complete and verified on disk.\n\n"
                f"Your RG DS will now restart cleanly into the official Windows XP "
                f"Out-of-Box Experience in {rem} seconds...",
                f_tah, 396, fill=(0, 0, 0), line_h=18,
            )
            ui.draw_xp_button(db, (dlg[2] - 130, dlg[3] - 38, dlg[2] - 14, dlg[3] - 12), "Restart Now", f_tah11, primary=True)
        elif dmode == "wifi_list":
            dlg = (192, 62, 624, 424)
            db.rectangle((dlg[0] + 4, dlg[1] + 4, dlg[2] + 4, dlg[3] + 4), fill=(36, 56, 128))
            db.rounded_rectangle(dlg, radius=6, fill=(236, 233, 216), outline=(0, 84, 227), width=2)
            db.rounded_rectangle((dlg[0], dlg[1], dlg[2], dlg[1] + 26), radius=5, fill=(0, 88, 230))
            db.rectangle((dlg[0], dlg[1] + 18, dlg[2], dlg[1] + 26), fill=(0, 88, 230))
            db.text((dlg[0] + 10, dlg[1] + 6), "Windows XP Professional Setup — Network Settings", font=f_tah_b12, fill=(255, 255, 255))
            db.rectangle((dlg[0] + 2, dlg[1] + 26, dlg[2] - 2, dlg[1] + 70), fill=(255, 255, 255))
            db.line([(dlg[0] + 2, dlg[1] + 70), (dlg[2] - 2, dlg[1] + 70)], fill=(172, 168, 153))
            db.text((dlg[0] + 14, dlg[1] + 32), "Connect to a Wireless Network (Optional)", font=f_tah_b, fill=(0, 0, 0))
            db.text((dlg[0] + 18, dlg[1] + 50), wmsg[:58], font=f_tah11, fill=(64, 64, 64))

            lb = (dlg[0] + 16, dlg[1] + 82, dlg[2] - 16, dlg[1] + 268)
            db.rectangle(lb, fill=(255, 255, 255), outline=(127, 157, 185))
            ny = lb[1] + 6
            for idx, (ssid, sec, sig) in enumerate(nets[:6]):
                sel = (idx == snet)
                if sel:
                    db.rectangle((lb[0] + 2, ny - 2, lb[2] - 2, ny + 24), fill=(49, 106, 197))
                    c1, c2 = (255, 255, 255), (220, 235, 255)
                else:
                    c1, c2 = (0, 0, 0), (96, 96, 96)
                db.text((lb[0] + 10, ny + 4), ssid[:24], font=f_tah_b12 if sel else f_tah, fill=c1)
                db.text((lb[2] - 110, ny + 4), f"{sec[:6]}  {sig}%", font=f_tah11, fill=c2)
                ny += 29

            ui.draw_xp_button(db, (dlg[0] + 16, dlg[3] - 34, dlg[0] + 94, dlg[3] - 10), "Skip", f_tah11)
            ui.draw_xp_button(db, (dlg[0] + 104, dlg[3] - 34, dlg[0] + 186, dlg[3] - 10), "Rescan", f_tah11)
            ui.draw_xp_button(db, (dlg[2] - 104, dlg[3] - 34, dlg[2] - 14, dlg[3] - 10), "Connect >", f_tah11, primary=True)
        elif dmode == "wifi_pw":
            ssid = nets[snet][0] if snet < len(nets) else ""
            dlg = (192, 56, 624, 218)
            db.rounded_rectangle(dlg, radius=6, fill=(236, 233, 216), outline=(0, 84, 227), width=2)
            db.rounded_rectangle((dlg[0], dlg[1], dlg[2], dlg[1] + 26), radius=5, fill=(0, 88, 230))
            db.text((dlg[0] + 10, dlg[1] + 6), f"Wi-Fi Password: {ssid[:28]}", font=f_tah_b12, fill=(255, 255, 255))
            db.text((dlg[0] + 16, dlg[1] + 40), "Enter network security key:", font=f_tah_b12, fill=(0, 0, 0))
            db.rectangle((dlg[0] + 16, dlg[1] + 62, dlg[2] - 16, dlg[1] + 92), fill=(255, 255, 255), outline=(0, 51, 153), width=2)
            db.text((dlg[0] + 24, dlg[1] + 70), ("•" * len(pw)) + "|", font=f_tah13, fill=(0, 0, 0))
            ui.draw_xp_button(db, (dlg[0] + 16, dlg[3] - 36, dlg[0] + 104, dlg[3] - 12), "< Back", f_tah11)
            ui.draw_xp_button(db, (dlg[2] - 116, dlg[3] - 36, dlg[2] - 16, dlg[3] - 12), "Connect", f_tah11, primary=True)
            kb.draw(db)
        else:
            # Clean status panel while installing in background
            card = (206, 118, 610, 340)
            db.rounded_rectangle(card, radius=6, fill=(76, 108, 206), outline=(168, 192, 245), width=1)
            ui.draw_shadow_text(db, (card[0] + 20, card[1] + 22), "Installing Windows XP", f_tah_b15, fill=(255, 255, 255), shadow=(28, 58, 140), offset=(1, 1))
            ui.draw_wrapped(
                db, (card[0] + 20, card[1] + 54),
                f"{sline}\n\n"
                f"Progress: {int(prog * 100)}%\n"
                f"Network: {connected_ssid if connected_ssid else 'Offline (configurable in Stage 3 OOBE)'}\n\n"
                "Please keep your RG DS plugged in. Setup will restart automatically when ready.",
                f_tah, 360, fill=(235, 244, 255), line_h=18,
            )

        db.text((14, 452), f"Working: {ffile[:46]}", font=f_tah11, fill=(195, 214, 255))
        for i in range(5):
            lvl = (i + dot_phase) % 4
            bot.paste(dots[lvl], (544 + i * 16, 455))

        win.blit_pair(top, bot)

    while True:
        now = time.monotonic()
        with lock:
            if reboot_at and now >= reboot_at:
                subprocess.run(["sync"], check=False)
                subprocess.run(["systemctl", "reboot"], check=False)
                time.sleep(10)

        if now - last_draw >= 0.65:
            dot_phase = (dot_phase + 1) % 4
            render()
            last_draw = now

        for ev in win.poll_events(timeout=0.08):
            if ev[0] == "expose":
                render()
            elif ev[0] == "tap":
                _, x, y = ev
                by = y - 480
                if by < 0:
                    continue
                with lock:
                    done = install_done
                    err = install_error
                    dmode = dlg_mode
                    nets = list(networks)
                    snet = sel_net
                if err:
                    if ui.in_rect(x, by, (200, 350, 350, 392)):  # Retry Setup (rollback & restart Stage 2)
                        threading.Thread(target=run_stage2_worker, kwargs={"force_rollback": True}, daemon=True).start()
                    elif ui.in_rect(x, by, (506, 350, 620, 392)):  # Reboot
                        subprocess.run(["sync"], check=False)
                        subprocess.run(["systemctl", "reboot"], check=False)
                        time.sleep(10)
                elif done:
                    if ui.in_rect(x, by, (490, 320, 620, 396)):
                        subprocess.run(["sync"], check=False)
                        subprocess.run(["systemctl", "reboot"], check=False)
                        time.sleep(10)
                elif dmode == "wifi_list":
                    if 208 <= x <= 608 and 144 <= by <= 330:
                        idx = (by - 148) // 29
                        if 0 <= idx < len(nets):
                            with lock:
                                sel_net = idx
                            render()
                    elif ui.in_rect(x, by, (208, 390, 286, 414)):  # Skip
                        with lock:
                            dlg_mode = "hidden"
                        render()
                    elif ui.in_rect(x, by, (296, 390, 378, 414)):  # Rescan
                        threading.Thread(target=bg_wifi_scan, daemon=True).start()
                    elif ui.in_rect(x, by, (520, 390, 610, 414)) and nets:  # Connect
                        ssid, sec, _ = nets[snet]
                        if sec.lower() == "open":
                            threading.Thread(target=connect_wifi, args=(ssid, ""), daemon=True).start()
                        else:
                            with lock:
                                wifi_pw = ""
                                dlg_mode = "wifi_pw"
                            render()
                elif dmode == "wifi_pw":
                    if ui.in_rect(x, by, (208, 182, 296, 206)):  # Back
                        with lock:
                            dlg_mode = "wifi_list"
                        render()
                    elif ui.in_rect(x, by, (508, 182, 608, 206)):  # Connect
                        ssid = nets[snet][0]
                        pw_cur = wifi_pw
                        threading.Thread(target=connect_wifi, args=(ssid, pw_cur), daemon=True).start()
                    else:
                        new_pw, act = kb.handle_tap(x, by, wifi_pw)
                        if act:
                            with lock:
                                wifi_pw = new_pw
                            if act in ("enter", "done") and nets:
                                ssid = nets[snet][0]
                                threading.Thread(target=connect_wifi, args=(ssid, new_pw), daemon=True).start()
                            render()


if __name__ == "__main__":
    main()
