#!/usr/bin/env python3
"""
Stage 1 of 3 — Pure Dual-Screen VGA Blue Text-Mode Setup (80x30 @ 8x16, #0000AA).

Runs on Boot 1 before any Microsoft files exist on disk:
  1. Auto-detects user's WindowsXPSP3.iso on /boot/, /media/, /mnt/, or hotplugged USB drives.
  2. Offers 4 clear actions (D-Pad/A or Touch):
       - Install on MicroSD Card (/dev/mmcblk1) — Safe & Easy
       - Install to Internal 32 GB eMMC (/dev/mmcblk0) — Fast Boot
       - Backup Entire Internal eMMC (/dev/mmcblk0) to USB/SD (.img.zst + .sha256)
       - Restore Internal eMMC (/dev/mmcblk0) from Backup (.img.zst)
  3. Copies ISO to /opt/rgds-xp/WindowsXPSP3.iso with the classic yellow progress bar.
  4. Runs rgds-extract-xp-assets.py to extract WINNTBBU.DLL, OOBE media, fonts, avatars,
     and the native 640x480 Windows XP Pro boot animation from NTOSKRNL.EX_ into Plymouth!
  5. Advances /var/lib/rgds-setup/state -> "stage2" and prompts the user to unplug their USB
     drive & connect a USB-C charger before performing a clean `sync && sync && systemctl reboot`.
"""
import glob
import hashlib
import importlib.util
import os
import shutil
import subprocess
import threading
import time

_spec = importlib.util.spec_from_file_location("rgds_ui_common", "/usr/local/sbin/rgds-ui-common.py")
ui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui)

STATE_FILE = "/var/lib/rgds-setup/state"
TARGET_ISO = "/opt/rgds-xp/WindowsXPSP3.iso"
USB_MNT = "/run/rgds-usb-iso"
EMMC_DEV = "/dev/mmcblk0"


def has_emmc():
    return os.path.exists(EMMC_DEV)


def running_from_emmc():
    try:
        src = subprocess.check_output(["findmnt", "-n", "-o", "SOURCE", "/"], text=True).strip()
        return src.startswith(EMMC_DEV)
    except Exception:
        return False


def validate_xp_iso(path):
    if not os.path.isfile(path):
        return False, "Not a file"
    try:
        sz = os.path.getsize(path)
        if sz < 100 * 1024 * 1024:
            return False, "Too small"
        out = subprocess.check_output(["7z", "l", path], stderr=subprocess.DEVNULL, text=True, timeout=15)
        up = out.upper()
        if "WINNTBBU.DLL" in up and "NTOSKRNL.EX_" in up and "EXPLORER.EX_" in up:
            return True, f"{sz // (1024 * 1024)} MB  (Valid Windows XP SP3 ISO)"
        return False, "Missing I386 XP setup files"
    except Exception as ex:
        return False, str(ex)


def mount_usb_rw_if_present():
    """Returns (mount_path, is_rw) for a connected USB partition, or (None, False)."""
    os.makedirs(USB_MNT, exist_ok=True)
    if subprocess.run(["mountpoint", "-q", USB_MNT]).returncode == 0:
        return USB_MNT, True
    for dev in sorted(glob.glob("/dev/sd[a-z][0-9]*") + glob.glob("/dev/sd[a-z]")):
        if subprocess.run(["mount", dev, USB_MNT], stderr=subprocess.DEVNULL).returncode == 0:
            return USB_MNT, True
        if subprocess.run(["mount", "-o", "ro", dev, USB_MNT], stderr=subprocess.DEVNULL).returncode == 0:
            return USB_MNT, False
    return None, False


def scan_for_iso_and_backups():
    usb_path, _ = mount_usb_rw_if_present()
    roots = ["/opt/rgds-xp", "/boot", "/var/backups"]
    roots.extend(sorted(glob.glob("/media/*")))
    roots.extend(sorted(glob.glob("/mnt/*")))
    if usb_path:
        roots.append(usb_path)

    found_iso, iso_info = None, "No WindowsXPSP3.iso detected yet"
    found_backup = None

    for r in roots:
        if not os.path.isdir(r):
            continue
        if not found_iso:
            for pat in (f"{r}/*.iso", f"{r}/*.ISO", f"{r}/*/*.iso"):
                for cand in sorted(glob.glob(pat)):
                    ok, info = validate_xp_iso(cand)
                    if ok:
                        found_iso, iso_info = cand, info
                        break
                if found_iso:
                    break
        if not found_backup:
            for pat in (f"{r}/rgds-emmc-backup*.img.zst", f"{r}/rgds-emmc-backup*.img"):
                matches = sorted(glob.glob(pat), reverse=True)
                if matches:
                    found_backup = matches[0]
    return found_iso, iso_info, found_backup


def pick_backup_dir():
    """Prefer writable USB drive with >= 6 GB free; fallback to /var/backups on MicroSD."""
    usb_path, is_rw = mount_usb_rw_if_present()
    if usb_path and is_rw:
        st = shutil.disk_usage(usb_path)
        if st.free >= 4 * 1024**3:
            return usb_path
    os.makedirs("/var/backups", exist_ok=True)
    st = shutil.disk_usage("/var/backups")
    if st.free >= 4 * 1024**3:
        return "/var/backups"
    raise RuntimeError("Need at least 4 GB free on a USB drive or MicroSD card for full eMMC backup.")


def main():
    win = ui.DualScreenWindow("RG DS Stage 1 Setup")

    # Phases: "select" | "confirm_restore" | "working" | "done_msg" | "reboot_prompt" | "error"
    phase = "select"
    iso_path, iso_info, backup_path = None, "Scanning /boot and USB drives...", None
    sel_idx = 0  # 0=MicroSD, 1=eMMC, 2=Backup eMMC, 3=Restore eMMC
    emmc_ok = has_emmc() and not running_from_emmc()
    progress = 0.0
    work_title = "Please wait..."
    work_status = "Waiting..."
    work_file = ""
    done_text = ""
    err_msg = ""
    last_scan = 0.0
    dirty = True

    def run_install_worker(src_iso, install_emmc):
        nonlocal phase, progress, work_title, work_status, work_file, err_msg, dirty
        try:
            work_title = "Setup is copying Windows XP installation files"
            os.makedirs("/opt/rgds-xp", exist_ok=True)
            os.makedirs("/var/lib/rgds-setup", exist_ok=True)

            if os.path.realpath(src_iso) != os.path.realpath(TARGET_ISO):
                work_status = "Copying WindowsXPSP3.iso..."
                work_file = os.path.basename(src_iso)
                total = max(1, os.path.getsize(src_iso))
                copied = 0
                dirty = True
                tmp_dst = TARGET_ISO + ".part"
                with open(src_iso, "rb") as fin, open(tmp_dst, "wb") as fout:
                    while True:
                        buf = fin.read(2 * 1024 * 1024)
                        if not buf:
                            break
                        fout.write(buf)
                        copied += len(buf)
                        progress = 0.55 * (copied / total)
                        dirty = True
                os.replace(tmp_dst, TARGET_ISO)
            else:
                progress = 0.55
                dirty = True

            work_status = "Extracting WINNTBBU.DLL, OOBE & XP boot logo..."
            work_file = "NTOSKRNL.EX_ -> Plymouth"
            progress = 0.68
            dirty = True
            r = subprocess.run(
                ["python3", "/usr/local/sbin/rgds-extract-xp-assets.py", TARGET_ISO],
                capture_output=True, text=True,
            )
            if r.returncode != 0:
                raise RuntimeError(f"Asset extraction failed: {(r.stderr or r.stdout)[-180:]}")
            progress = 0.85
            dirty = True

            with open(STATE_FILE, "w") as f:
                f.write("stage2\n")

            if install_emmc and os.path.exists("/usr/local/sbin/rgds-install-to-emmc.sh"):
                work_status = "Cloning prepared system to internal 32 GB eMMC..."
                work_file = EMMC_DEV
                progress = 0.90
                dirty = True
                er = subprocess.run(
                    ["/usr/local/sbin/rgds-install-to-emmc.sh", "--yes"],
                    capture_output=True, text=True,
                )
                if er.returncode != 0:
                    raise RuntimeError(f"eMMC install failed: {(er.stderr or er.stdout)[-180:]}")

            work_status = "Flushing disk buffers (sync)..."
            work_file = "sync"
            progress = 0.98
            dirty = True
            subprocess.run(["sync"], check=False)
            if subprocess.run(["mountpoint", "-q", USB_MNT]).returncode == 0:
                subprocess.run(["umount", USB_MNT], stderr=subprocess.DEVNULL)
            subprocess.run(["sync"], check=False)

            progress = 1.0
            phase = "reboot_prompt"
            dirty = True
        except Exception as ex:
            err_msg = str(ex)
            phase = "error"
            dirty = True

    def run_emmc_backup_worker():
        nonlocal phase, progress, work_title, work_status, work_file, done_text, backup_path, err_msg, dirty
        try:
            work_title = "Backing up ENTIRE Internal 32 GB eMMC (/dev/mmcblk0)"
            dst_dir = pick_backup_dir()
            ts = time.strftime("%Y%m%d-%H%M%S")
            out_file = os.path.join(dst_dir, f"rgds-emmc-backup-{ts}.img.zst")
            work_status = f"Compressing /dev/mmcblk0 -> {os.path.basename(out_file)}"
            work_file = out_file
            dirty = True

            total_bytes = int(subprocess.check_output(["blockdev", "--getsize64", EMMC_DEV], text=True).strip())
            proc = subprocess.Popen(["zstd", "-T0", "-3", "-o", out_file], stdin=subprocess.PIPE)
            read_bytes = 0
            with open(EMMC_DEV, "rb") as fdev:
                while True:
                    chunk = fdev.read(4 * 1024 * 1024)
                    if not chunk:
                        break
                    proc.stdin.write(chunk)
                    read_bytes += len(chunk)
                    progress = min(0.95, 0.95 * (read_bytes / max(1, total_bytes)))
                    dirty = True
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError("zstd compression failed during eMMC backup.")

            work_status = "Computing SHA-256 verification checksum..."
            work_file = os.path.basename(out_file) + ".sha256"
            progress = 0.97
            dirty = True
            h = hashlib.sha256()
            with open(out_file, "rb") as fb:
                while True:
                    b = fb.read(4 * 1024 * 1024)
                    if not b:
                        break
                    h.update(b)
            with open(out_file + ".sha256", "w") as fs:
                fs.write(f"{h.hexdigest()}  {os.path.basename(out_file)}\n")

            subprocess.run(["sync"], check=False)
            sz_mb = os.path.getsize(out_file) // (1024 * 1024)
            backup_path = out_file
            done_text = (
                f"Full eMMC backup complete ({sz_mb} MB compressed)!\n"
                f"Saved to: {out_file}\n"
                f"SHA-256 sidecar written for safe future restore."
            )
            progress = 1.0
            phase = "done_msg"
            dirty = True
        except Exception as ex:
            err_msg = str(ex)
            phase = "error"
            dirty = True

    def run_emmc_restore_worker(src_backup):
        nonlocal phase, progress, work_title, work_status, work_file, done_text, err_msg, dirty
        try:
            work_title = "Restoring Internal 32 GB eMMC (/dev/mmcblk0)"
            work_status = f"Restoring from {os.path.basename(src_backup)}..."
            work_file = EMMC_DEV
            progress = 0.05
            dirty = True
            r = subprocess.run(
                ["/usr/local/sbin/rgds-restore-emmc.sh", src_backup, "--yes"],
                capture_output=True, text=True,
            )
            if r.returncode != 0:
                raise RuntimeError(f"eMMC restore failed: {(r.stderr or r.stdout)[-180:]}")
            progress = 1.0
            done_text = (
                "Internal 32 GB eMMC (/dev/mmcblk0) restored cleanly!\n"
                "You can now power off & remove MicroSD to boot stock OS,\n"
                "or return to Setup."
            )
            phase = "done_msg"
            dirty = True
        except Exception as ex:
            err_msg = str(ex)
            phase = "error"
            dirty = True

    def render():
        t = ui.VGAConsole()
        t.puts(2, 1, "Windows XP Professional Setup", ui.VGA_GRAY)
        t.puts(0, 2, "═" * 34, ui.VGA_GRAY)
        t.puts(3, 4, "Welcome to Setup (Anbernic RG DS Dual-Screen Edition).", ui.VGA_WHITE)
        t.puts(3, 6, "This portion of Setup prepares your handheld to run genuine", ui.VGA_GRAY)
        t.puts(3, 7, "Windows XP Professional SP3 using Box64 + Win4Wine on ARM64.", ui.VGA_GRAY)

        t.puts(3, 10, "Detected installation media & eMMC backups:", ui.VGA_GRAY)
        t.box(3, 11, 76, 17, double=True, fg=ui.VGA_GRAY)
        if iso_path:
            t.puts(5, 12, "XP ISO   : FOUND — Ready to install!", ui.VGA_YELLOW)
            t.puts(5, 13, f"Path     : {iso_path[:62]}", ui.VGA_WHITE)
            t.puts(5, 14, f"Details  : {iso_info[:62]}", ui.VGA_CYAN)
        else:
            t.puts(5, 12, "XP ISO   : WAITING FOR WindowsXPSP3.iso ...", ui.VGA_YELLOW)
            t.puts(5, 13, "Plug in a USB drive with WindowsXPSP3.iso (32-bit SP3),", ui.VGA_WHITE)
            t.puts(5, 14, "or place it on the FAT32 /boot partition.", ui.VGA_WHITE)
        if backup_path:
            t.puts(5, 16, f"eMMC Bak : {backup_path[:62]}", ui.VGA_CYAN)
        else:
            t.puts(5, 16, "eMMC Bak : None found (Option 3 creates a full backup!)", ui.VGA_GRAY)

        t.puts(3, 19, "Hardware detected on this Rockchip RK3568 handheld:", ui.VGA_GRAY)
        t.puts(5, 21, "• Displays : DSI-2 (Top) + DSI-1 (Bottom) 640x480 Dual Touch", ui.VGA_GRAY)
        t.puts(5, 22, "• Storage  : /dev/mmcblk1 (MicroSD) + /dev/mmcblk0 (32GB eMMC)", ui.VGA_GRAY)
        t.puts(5, 23, "• Audio    : RK817 HPOL/HPOR -> Stereo Amps  •  Box64 + ntsync", ui.VGA_GRAY)

        t.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
        t.puts(2, 29, "Stage 1 of 3: Text-Mode Preparation & eMMC Tools", ui.VGA_BLACK, ui.VGA_GRAY)
        t.puts(55, 29, "RG DS (RK3568)", ui.VGA_BLACK, ui.VGA_GRAY)

        b = ui.VGAConsole()
        b.puts(2, 1, "Windows XP Professional Setup — Actions & Storage", ui.VGA_GRAY)
        b.puts(0, 2, "═" * 52, ui.VGA_GRAY)

        if phase == "select":
            b.puts(3, 4, "Select an action (D-Pad/Tap to highlight, ENTER/A to run):", ui.VGA_GRAY)
            b.box(3, 5, 76, 15, double=False, fg=ui.VGA_GRAY)
            opts = [
                "1. Install XP on MicroSD Card (/dev/mmcblk1) — Safe & Easy",
                "2. Install XP on Internal 32 GB eMMC (/dev/mmcblk0)" if emmc_ok else "2. Install on eMMC (Boot from MicroSD to enable)",
                "3. Backup ENTIRE Internal eMMC -> .img.zst (Recommended First!)" if emmc_ok else "3. Backup Internal eMMC (Unavailable)",
                f"4. Restore Internal eMMC from Backup" if (emmc_ok and backup_path) else "4. Restore Internal eMMC (Insert USB/SD with backup)",
            ]
            for i, txt in enumerate(opts):
                row = 7 + i * 2
                if i == sel_idx:
                    b.fill_row(row, bg=ui.VGA_GRAY, fg=ui.VGA_BLUE, c1=5, c2=75)
                    b.puts(6, row, f"► {txt[:66]}", ui.VGA_BLUE, ui.VGA_GRAY)
                else:
                    b.puts(6, row, f"  {txt[:66]}", ui.VGA_GRAY, ui.VGA_BLUE)

            b.box(8, 17, 71, 24, double=True, fg=ui.VGA_GRAY)
            if sel_idx in (0, 1):
                if iso_path:
                    b.puts(15, 19, "Press ENTER (A) or TAP HERE to start Stage 1!", ui.VGA_YELLOW)
                    b.puts(12, 21, "Copies ISO, installs native XP boot screen, then", ui.VGA_WHITE)
                    b.puts(12, 22, "prompts to unplug USB & plug in charger before reboot.", ui.VGA_WHITE)
                else:
                    b.puts(15, 19, "Insert USB drive with WindowsXPSP3.iso first...", ui.VGA_YELLOW)
                    b.puts(18, 21, "Tap here or press R to rescan drives.", ui.VGA_GRAY)
            elif sel_idx == 2:
                b.puts(13, 19, "Press ENTER (A) or TAP HERE to back up 32 GB eMMC!", ui.VGA_YELLOW)
                b.puts(12, 21, "Saves compressed .img.zst + .sha256 to USB or SD", ui.VGA_WHITE)
                b.puts(12, 22, "so you can restore stock Anbernic OS anytime.", ui.VGA_WHITE)
            else:
                b.puts(14, 19, "Press ENTER (A) or TAP HERE to restore eMMC!" if backup_path else "No rgds-emmc-backup*.img.zst found yet.", ui.VGA_YELLOW)
                b.puts(12, 21, f"File: {(os.path.basename(backup_path) if backup_path else 'Plug USB with backup')[:54]}", ui.VGA_CYAN)

            b.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
            b.puts(2, 29, "ENTER/A=Run Selected   UP/DN=Move   R=Rescan USB", ui.VGA_BLACK, ui.VGA_GRAY)

        elif phase == "confirm_restore":
            b.box(4, 5, 75, 22, double=True, fg=ui.VGA_RED)
            b.puts(18, 7, "WARNING: CONFIRM FULL eMMC RESTORE!", ui.VGA_RED)
            b.puts(7, 10, "This will OVERWRITE all data on /dev/mmcblk0 with:", ui.VGA_WHITE)
            b.puts(7, 12, f"{(backup_path or '')[:64]}", ui.VGA_YELLOW)
            b.puts(7, 15, "Do NOT unplug power while restoring.", ui.VGA_CYAN)
            b.fill_row(18, bg=ui.VGA_GRAY, fg=ui.VGA_BLUE, c1=10, c2=40)
            b.puts(12, 18, "► ENTER / TAP: RESTORE NOW", ui.VGA_BLUE, ui.VGA_GRAY)
            b.fill_row(18, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK, c1=44, c2=68)
            b.puts(47, 18, "ESC / TAP: CANCEL", ui.VGA_BLACK, ui.VGA_GRAY)
            b.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
            b.puts(2, 29, "ENTER=Confirm Restore   ESC=Cancel", ui.VGA_BLACK, ui.VGA_GRAY)

        elif phase == "working":
            b.puts(10, 7, work_title[:62], ui.VGA_WHITE)
            b.puts(14, 9, "Do NOT power off or unplug storage during this step.", ui.VGA_YELLOW)
            b.box(6, 13, 73, 22, double=True, fg=ui.VGA_GRAY)
            b.puts(9, 14, work_status[:60], ui.VGA_GRAY)
            b.puts(38, 16, f"{int(progress * 100):3d}%", ui.VGA_WHITE)
            b.box(9, 17, 70, 19, double=False, fg=ui.VGA_GRAY)
            for c in range(10, 10 + int(progress * 60)):
                b.put_char(c, 18, "█", ui.VGA_YELLOW, ui.VGA_BLUE)
            b.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
            b.puts(2, 29, "Working...", ui.VGA_BLACK, ui.VGA_GRAY)
            b.puts(36, 29, f"│ {work_file[:40]}", ui.VGA_BLACK, ui.VGA_GRAY)

        elif phase == "done_msg":
            b.box(4, 6, 75, 22, double=True, fg=ui.VGA_CYAN)
            b.puts(24, 8, "Operation Completed Cleanly!", ui.VGA_YELLOW)
            for i, line in enumerate(done_text.splitlines()[:5]):
                b.puts(7, 11 + i * 2, line[:64], ui.VGA_WHITE)
            b.fill_row(20, bg=ui.VGA_GRAY, fg=ui.VGA_BLUE, c1=18, c2=62)
            b.puts(21, 20, "► Press ENTER (A) or TAP to Continue ◄", ui.VGA_BLUE, ui.VGA_GRAY)
            b.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
            b.puts(2, 29, "ENTER/TAP=Return to Stage 1 Menu", ui.VGA_BLACK, ui.VGA_GRAY)

        elif phase == "reboot_prompt":
            b.box(4, 5, 75, 22, double=True, fg=ui.VGA_YELLOW)
            b.puts(18, 7, "Stage 1 Complete — Ready to Reboot!", ui.VGA_YELLOW)
            b.puts(7, 10, "Windows XP installation files and the native 640x480", ui.VGA_WHITE)
            b.puts(7, 11, "Windows XP Professional boot screen are now installed.", ui.VGA_WHITE)
            b.puts(7, 14, "1. You may now UNPLUG your USB flash drive.", ui.VGA_CYAN)
            b.puts(7, 15, "2. Please PLUG IN a USB-C charger so the battery stays full", ui.VGA_CYAN)
            b.puts(7, 16, "   during Stage 2 (Windows XP GUI Setup).", ui.VGA_CYAN)
            b.fill_row(19, bg=ui.VGA_GRAY, fg=ui.VGA_BLUE, c1=16, c2=64)
            b.puts(19, 19, "► Press ENTER (A) or TAP HERE to Reboot Now ◄", ui.VGA_BLUE, ui.VGA_GRAY)
            b.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
            b.puts(2, 29, "ENTER/A/TAP=Clean Reboot into Windows XP Setup (Stage 2)", ui.VGA_BLACK, ui.VGA_GRAY)

        elif phase == "error":
            b.box(4, 6, 75, 21, double=True, fg=ui.VGA_RED)
            b.puts(22, 8, "Stage 1 Setup Encountered an Error", ui.VGA_RED)
            b.puts(7, 11, err_msg[:64], ui.VGA_WHITE)
            b.puts(7, 12, err_msg[64:128], ui.VGA_WHITE)
            b.puts(7, 16, "Press ENTER (A) or TAP to return to menu.", ui.VGA_YELLOW)
            b.fill_row(29, bg=ui.VGA_GRAY, fg=ui.VGA_BLACK)
            b.puts(2, 29, "ENTER/TAP=Return to Stage 1 Menu", ui.VGA_BLACK, ui.VGA_GRAY)

        win.blit_pair(t.img, b.img)

    def trigger_selected():
        nonlocal phase, progress, dirty
        if sel_idx == 0 and iso_path:
            progress = 0.0
            phase = "working"
            dirty = True
            threading.Thread(target=run_install_worker, args=(iso_path, False), daemon=True).start()
        elif sel_idx == 1 and iso_path and emmc_ok:
            progress = 0.0
            phase = "working"
            dirty = True
            threading.Thread(target=run_install_worker, args=(iso_path, True), daemon=True).start()
        elif sel_idx == 2 and emmc_ok:
            progress = 0.0
            phase = "working"
            dirty = True
            threading.Thread(target=run_emmc_backup_worker, daemon=True).start()
        elif sel_idx == 3 and emmc_ok and backup_path:
            phase = "confirm_restore"
            dirty = True

    last_rendered_phase = None

    while True:
        now = time.monotonic()
        if phase == "select" and (not iso_path or not backup_path) and now - last_scan >= 2.5:
            iso_path, iso_info, backup_path = scan_for_iso_and_backups()
            last_scan = now
            dirty = True

        if dirty or phase != last_rendered_phase:
            # Clear dirty BEFORE rendering so worker updates during render() are never lost!
            dirty = False
            last_rendered_phase = phase
            render()

        for ev in win.poll_events(timeout=0.15):
            if ev[0] == "expose":
                dirty = True
            elif ev[0] == "key":
                k = ev[1]
                if phase == "select":
                    if k == "Up":
                        sel_idx = (sel_idx - 1) % 4
                        dirty = True
                    elif k == "Down":
                        sel_idx = (sel_idx + 1) % 4
                        dirty = True
                    elif k in ("r", "R"):
                        iso_path, iso_info, backup_path = scan_for_iso_and_backups()
                        last_scan = time.monotonic()
                        dirty = True
                    elif k in ("Return", "space"):
                        trigger_selected()
                elif phase == "confirm_restore":
                    if k in ("Return", "space", "y", "Y"):
                        progress = 0.0
                        phase = "working"
                        dirty = True
                        threading.Thread(target=run_emmc_restore_worker, args=(backup_path,), daemon=True).start()
                    elif k == "Escape":
                        phase = "select"
                        dirty = True
                elif phase == "reboot_prompt" and k in ("Return", "space"):
                    subprocess.run(["sync"], check=False)
                    subprocess.run(["sync"], check=False)
                    subprocess.run(["systemctl", "reboot"], check=False)
                    time.sleep(10)
                elif phase in ("done_msg", "error") and k in ("Return", "space", "Escape"):
                    phase = "select"
                    dirty = True
            elif ev[0] == "tap":
                _, x, y = ev
                by = y - 480
                if by < 0:
                    continue
                if phase == "select":
                    if 104 <= by < 236:
                        idx = (by - 104) // 32
                        if 0 <= idx < 4:
                            sel_idx = idx
                            dirty = True
                    elif by >= 260:
                        if sel_idx in (0, 1) and not iso_path:
                            iso_path, iso_info, backup_path = scan_for_iso_and_backups()
                            last_scan = time.monotonic()
                            dirty = True
                        else:
                            trigger_selected()
                elif phase == "confirm_restore":
                    if 270 <= by <= 325:
                        if x < 340:
                            progress = 0.0
                            phase = "working"
                            dirty = True
                            threading.Thread(target=run_emmc_restore_worker, args=(backup_path,), daemon=True).start()
                        else:
                            phase = "select"
                            dirty = True
                elif phase == "reboot_prompt" and by >= 200:
                    subprocess.run(["sync"], check=False)
                    subprocess.run(["sync"], check=False)
                    subprocess.run(["systemctl", "reboot"], check=False)
                    time.sleep(10)
                elif phase in ("done_msg", "error"):
                    phase = "select"
                    dirty = True


if __name__ == "__main__":
    main()
