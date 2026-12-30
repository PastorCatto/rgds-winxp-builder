#!/usr/bin/env python3
"""
Anbernic RG DS — Windows 7 Stage 1: Install Windows
Top screen (640x480): Authentic Windows 7 Setup drive & BYO ISO picker.
Bottom screen (640x480): Genuine Windows 7 branding + RG DS eMMC backup/restore/diagnostics.
"""
import os
import shutil
import subprocess
import sys
import time
from PIL import Image, ImageDraw

sys.path.insert(0, "/usr/local/sbin")
sys.path.insert(0, "/usr/local/lib/rgds")

from win7_setup_ui import (
    STATE_DIR, Win7DualWindow, get_font, load_cover_bg, draw_win7_logo, draw_setup_dialog,
    draw_win7_button, draw_aero_progress, scan_win7_isos, in_rect,
)


def get_block_size_gb(dev):
    try:
        out = subprocess.check_output(["lsblk", "-bdno", "SIZE", dev], stderr=subprocess.DEVNULL).decode().strip()
        return int(out) / (1024 ** 3)
    except Exception:
        return 0.0


def detect_drives():
    drives = []
    # Check internal eMMC (mmcblk0) and MicroSD (mmcblk1)
    root_src = ""
    try:
        root_src = subprocess.check_output(["findmnt", "-no", "SOURCE", "/"], stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        pass
    if os.path.exists("/dev/mmcblk0"):
        sz = get_block_size_gb("/dev/mmcblk0")
        drives.append({
            "id": "emmc",
            "name": "Disk 0 Partition 1: RG DS eMMC",
            "size": f"{sz:.1f} GB" if sz > 1 else "29.1 GB",
            "type": "Primary (Internal)",
            "is_root": "mmcblk0" in root_src,
        })
    if os.path.exists("/dev/mmcblk1"):
        sz = get_block_size_gb("/dev/mmcblk1")
        drives.append({
            "id": "sd",
            "name": "Disk 1 Partition 1: MicroSD Card",
            "size": f"{sz:.1f} GB" if sz > 1 else "Portable SD",
            "type": "Portable SD",
            "is_root": "mmcblk1" in root_src,
        })
    if not drives:
        drives.append({"id": "sd", "name": "Disk 0 Partition 1: System Storage", "size": "Available", "type": "Primary", "is_root": True})
    return drives


def run_utility(win, title, cmd):
    """Run an RG DS utility script (eMMC backup/restore/diagnostics) with live output."""
    lines = [f"Running: {title}...", ""]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    while True:
        line = proc.stdout.readline()
        if line:
            lines.append(line.rstrip()[:72])
            if len(lines) > 16:
                lines = lines[-16:]
        elif proc.poll() is not None:
            break
        canvas = Image.new("RGBA", (640, 960), (0, 0, 0, 255))
        top = load_cover_bg(640, 480)
        ix0, iy0, ix1, iy1 = draw_setup_dialog(top, title="Install Windows", active_step=1)
        d = ImageDraw.Draw(top)
        d.text((ix0 + 18, iy0 + 14), title, font=get_font(16, False), fill=(0, 51, 153, 255))
        d.rectangle([ix0 + 18, iy0 + 44, ix1 - 18, iy1 - 20], fill=(18, 24, 34, 255), outline=(120, 140, 160, 255))
        yy = iy0 + 52
        for ln in lines:
            d.text((ix0 + 26, yy), ln, font=get_font(11, False), fill=(220, 236, 250, 255))
            yy += 17
        bot = load_cover_bg(640, 480)
        draw_win7_logo(bot, 320, 240, dark_text=False)
        canvas.paste(top, (0, 0))
        canvas.paste(bot, (0, 480))
        win.blit(canvas)
    rc = proc.returncode
    lines.append("")
    lines.append("Completed successfully. Tap screen to return." if rc == 0 else f"Exited with code {rc}. Tap screen to return.")
    canvas = Image.new("RGBA", (640, 960), (0, 0, 0, 255))
    top = load_cover_bg(640, 480)
    ix0, iy0, ix1, iy1 = draw_setup_dialog(top, title="Install Windows", active_step=1)
    d = ImageDraw.Draw(top)
    d.text((ix0 + 18, iy0 + 14), title, font=get_font(16, False), fill=(0, 51, 153, 255))
    d.rectangle([ix0 + 18, iy0 + 44, ix1 - 18, iy1 - 20], fill=(18, 24, 34, 255), outline=(120, 140, 160, 255))
    yy = iy0 + 52
    for ln in lines[-16:]:
        d.text((ix0 + 26, yy), ln, font=get_font(11, False), fill=(220, 236, 250, 255))
        yy += 17
    bot = load_cover_bg(640, 480)
    draw_win7_logo(bot, 320, 240, dark_text=False)
    canvas.paste(top, (0, 0))
    canvas.paste(bot, (0, 480))
    win.blit(canvas)
    while True:
        ev = win.poll_event(0.1)
        if ev and ev[0] in ("click", "key"):
            break


def main():
    os.makedirs(STATE_DIR, exist_ok=True)
    win = Win7DualWindow("Install Windows")

    drives = detect_drives()
    sel_drive = 0
    isos = scan_win7_isos()
    sel_iso = 0
    fast_extracted = False
    status_msg = ""

    def ensure_fast_assets():
        nonlocal fast_extracted
        if isos and not fast_extracted:
            subprocess.run(
                ["python3", "/usr/local/sbin/rgds-extract-win7-setup-assets.py", "--fast", isos[sel_iso]],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            fast_extracted = True

    ensure_fast_assets()

    # Interactive button rects (in 640x960 coordinates)
    next_rect = (504, 370, 594, 400)
    refresh_rect = (42, 266, 118, 290)
    cycle_iso_rect = (126, 266, 480, 290)
    util_rects = [
        ((56, 480 + 132, 584, 480 + 204), "Backup Stock Android eMMC to SD",
         "Saves full compressed .img.zst + SHA-256 checksum before flashing",
         ["/usr/local/sbin/rgds-backup-emmc.sh"]),
        ((56, 480 + 218, 584, 480 + 290), "Restore eMMC Backup from SD",
         "Restores your original Anbernic RG DS Android OS cleanly",
         ["/usr/local/sbin/rgds-restore-emmc.sh"]),
        ((56, 480 + 304, 584, 480 + 376), "Wi-Fi & Hardware Diagnostics",
         "Test dual touchscreens, gamepad buttons & RK817 battery sensor",
         ["/usr/local/sbin/rgds-diag.sh"]),
    ]

    def draw_ui(busy_text=None, busy_pct=None):
        canvas = Image.new("RGBA", (640, 960), (0, 0, 0, 255))
        top = load_cover_bg(640, 480)
        ix0, iy0, ix1, iy1 = draw_setup_dialog(top, title="Install Windows", active_step=1)
        d = ImageDraw.Draw(top)

        d.text((ix0 + 18, iy0 + 14), "Where do you want to install Windows?", font=get_font(17, False), fill=(0, 51, 153, 255))

        # Drive list box
        lx0, ly0, lx1, ly1 = ix0 + 18, iy0 + 46, ix1 - 18, iy0 + 204
        d.rectangle([lx0, ly0, lx1, ly1], fill=(255, 255, 255, 255), outline=(145, 160, 176, 255), width=1)
        d.rectangle([lx0 + 1, ly0 + 1, lx1 - 1, ly0 + 24], fill=(242, 246, 250, 255))
        d.line([(lx0 + 1, ly0 + 24), (lx1 - 1, ly0 + 24)], fill=(210, 218, 226, 255))
        d.text((lx0 + 10, ly0 + 6), "Name", font=get_font(11, False), fill=(70, 82, 96, 255))
        d.text((lx0 + 295, ly0 + 6), "Total size", font=get_font(11, False), fill=(70, 82, 96, 255))
        d.text((lx0 + 400, ly0 + 6), "Type", font=get_font(11, False), fill=(70, 82, 96, 255))

        for i, drv in enumerate(drives):
            ry0 = ly0 + 28 + i * 38
            ry1 = ry0 + 34
            if i == sel_drive:
                d.rectangle([lx0 + 2, ry0, lx1 - 2, ry1], fill=(214, 234, 252, 255), outline=(126, 176, 224, 255))
            d.text((lx0 + 10, ry0 + 9), drv["name"], font=get_font(12, False), fill=(18, 26, 36, 255))
            d.text((lx0 + 295, ry0 + 9), drv["size"], font=get_font(12, False), fill=(18, 26, 36, 255))
            d.text((lx0 + 400, ry0 + 9), drv["type"], font=get_font(12, False), fill=(18, 26, 36, 255))

        # Action links (Refresh / Select ISO)
        d.text((refresh_rect[0], refresh_rect[1] + 2), "Refresh", font=get_font(12, False), fill=(0, 102, 204, 255))
        if isos:
            iso_name = os.path.basename(isos[sel_iso])
            if len(iso_name) > 40:
                iso_name = iso_name[:37] + "..."
            d.text((cycle_iso_rect[0], cycle_iso_rect[1] + 2), f"ISO: {iso_name}", font=get_font(12, False), fill=(0, 102, 204, 255))
            d.text((ix0 + 18, iy0 + 242), "Verified: sources/install.wim + sources/boot.wim + spwizimg.dll",
                   font=get_font(11, False), fill=(46, 125, 50, 255))
        else:
            d.text((cycle_iso_rect[0], cycle_iso_rect[1] + 2), "No Windows 7 SP1 x64 ISO found!", font=get_font(12, True), fill=(192, 48, 38, 255))
            d.text((ix0 + 18, iy0 + 242), "Place Windows 7 SP1 x64 ISO in /boot/rgds-iso/ or USB drive, then tap Refresh.",
                   font=get_font(11, False), fill=(110, 48, 42, 255))

        if status_msg:
            d.text((ix0 + 18, iy0 + 266), status_msg[:74], font=get_font(11, False), fill=(26, 72, 128, 255))

        if busy_text:
            d.text((ix0 + 18, iy0 + 292), busy_text, font=get_font(12, True), fill=(16, 68, 132, 255))
            if busy_pct is not None:
                draw_aero_progress(top, (ix0 + 18, iy0 + 314, ix1 - 120, iy0 + 332), busy_pct)

        draw_win7_button(top, next_rect, "Next", primary=True, disabled=(not isos or busy_text is not None))

        # Bottom screen: Windows 7 blue background + logo + RG DS utility panel
        bot = load_cover_bg(640, 480)
        ov = Image.new("RGBA", (640, 480), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        od.rounded_rectangle([36, 46, 604, 444], radius=10, fill=(10, 38, 76, 148), outline=(170, 214, 248, 160), width=1)
        bot = Image.alpha_composite(bot, ov)
        draw_win7_logo(bot, 220, 92, dark_text=False, max_w=240, max_h=44)

        bd = ImageDraw.Draw(bot)
        for rect, title, sub, _ in util_rects:
            x0, y0, x1, y1 = rect[0], rect[1] - 480, rect[2], rect[3] - 480
            bd.rounded_rectangle([x0, y0, x1, y1], radius=6, fill=(242, 248, 254, 238), outline=(140, 182, 220, 255), width=1)
            bd.text((x0 + 16, y0 + 14), title, font=get_font(14, True), fill=(12, 62, 118, 255))
            bd.text((x0 + 16, y0 + 38), sub, font=get_font(11, False), fill=(62, 78, 96, 255))

        bd.text((56, 404), "Touch or D-Pad + A (Select)  •  B (Refresh)  •  Runtime-extracted Windows 7 Setup UI",
                font=get_font(11, False), fill=(215, 234, 250, 235))

        canvas.paste(top, (0, 0))
        canvas.paste(bot, (0, 480))
        win.blit(canvas)

    def proceed_to_stage2():
        iso = isos[sel_iso]
        drv = drives[sel_drive]
        draw_ui("Preparing Windows 7 boot animation (bootres.dll)...", 25)
        ok_boot = subprocess.run(
            ["python3", "/usr/local/sbin/rgds-extract-win7-setup-assets.py", "--boot", iso],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0
        if ok_boot and shutil.which("plymouth-set-default-theme"):
            draw_ui("Updating initramfs with Windows 7 boot orb...", 55)
            subprocess.run(["plymouth-set-default-theme", "-R", "rgds-win7-boot"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Persist ISO path (copy to local storage if it lives on a removable USB mount)
        final_iso = iso
        if iso.startswith(("/run/rgds-usb-iso/", "/media/", "/mnt/", "/run/media/")):
            draw_ui("Copying Windows 7 ISO to local staging area...", 75)
            final_iso = os.path.join(STATE_DIR, "win7.iso")
            shutil.copy2(iso, final_iso)

        with open(os.path.join(STATE_DIR, "iso_path"), "w") as f:
            f.write(final_iso + "\n")
        with open(os.path.join(STATE_DIR, "target_drive"), "w") as f:
            f.write(drv["id"] + "\n")

        # If user selected internal eMMC while booted from SD, clone OS to eMMC
        if drv["id"] == "emmc" and not drv["is_root"] and os.path.exists("/usr/local/sbin/rgds-install-to-emmc.sh"):
            draw_ui("Installing system image to internal 32 GB eMMC...", 88)
            subprocess.run(["/usr/local/sbin/rgds-install-to-emmc.sh"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        with open(os.path.join(STATE_DIR, "state"), "w") as f:
            f.write("stage2\n")
        draw_ui("Restarting into Windows 7 Setup (Stage 2)...", 100)
        subprocess.run(["sync"])
        time.sleep(1.0)
        subprocess.run(["systemctl", "reboot"])
        sys.exit(0)

    draw_ui()
    while True:
        ev = win.poll_event(0.1)
        if not ev:
            continue
        if ev[0] == "click":
            px, py = ev[1], ev[2]
            # Drive selection rows
            for i in range(len(drives)):
                ry0 = 50 + 46 + 28 + i * 38
                if 40 <= px <= 600 and ry0 <= py <= ry0 + 34:
                    sel_drive = i
                    draw_ui()
                    break
            if in_rect(px, py, refresh_rect):
                isos = scan_win7_isos()
                sel_iso = 0
                fast_extracted = False
                ensure_fast_assets()
                status_msg = f"Found {len(isos)} Windows 7 ISO(s)." if isos else "No Windows 7 ISO found yet."
                draw_ui()
            elif isos and in_rect(px, py, cycle_iso_rect):
                sel_iso = (sel_iso + 1) % len(isos)
                fast_extracted = False
                ensure_fast_assets()
                draw_ui()
            elif isos and in_rect(px, py, next_rect):
                proceed_to_stage2()
            else:
                for rect, title, _, cmd in util_rects:
                    if in_rect(px, py, rect):
                        if os.path.exists(cmd[0]):
                            run_utility(win, title, cmd)
                        else:
                            status_msg = f"Utility not found: {cmd[0]}"
                        draw_ui()
                        break
        elif ev[0] == "key":
            k = ev[1]
            if k in ("Up", "Down") and len(drives) > 1:
                sel_drive = (sel_drive + 1) % len(drives)
                draw_ui()
            elif k in ("Return", "space") and isos:
                proceed_to_stage2()
            elif k in ("r", "R", "Escape"):
                isos = scan_win7_isos()
                sel_iso = 0
                fast_extracted = False
                ensure_fast_assets()
                draw_ui()


if __name__ == "__main__":
    main()
