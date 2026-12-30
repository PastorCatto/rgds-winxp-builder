#!/usr/bin/env python3
"""
Shared Windows 7 Setup & OOBE UI helpers (640x960 dual-screen Pillow renderer).
Uses genuine runtime-extracted Windows 7 Setup artwork from
/var/lib/rgds-setup/win7-assets/ whenever available, with clean-room fallbacks.
"""
import glob
import os
import subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ASSETS_DIR = "/var/lib/rgds-setup/win7-assets"
STATE_DIR = "/var/lib/rgds-setup"

_FONT_CACHE = {}


def get_font(size, bold=False):
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    f = None
    for p in paths:
        if os.path.exists(p):
            try:
                f = ImageFont.truetype(p, size)
                break
            except Exception:
                pass
    if f is None:
        f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def load_cover_bg(w=640, h=480, prefer_wallpaper=False):
    """Load runtime-extracted Win7 Setup/OOBE background scaled to cover (w, h)."""
    if prefer_wallpaper:
        cands = [
            os.path.join(ASSETS_DIR, "img0.jpg"),
            os.path.join(ASSETS_DIR, "oobe_bg.bmp"),
            os.path.join(ASSETS_DIR, "spwiz_bg.bmp"),
            os.path.join(ASSETS_DIR, "background_cli.bmp"),
        ]
    else:
        cands = [
            os.path.join(ASSETS_DIR, "spwiz_bg.bmp"),
            os.path.join(ASSETS_DIR, "background_cli.bmp"),
            os.path.join(ASSETS_DIR, "oobe_bg.bmp"),
            os.path.join(ASSETS_DIR, "img0.jpg"),
        ]
    for p in cands:
        if os.path.exists(p):
            try:
                im = Image.open(p).convert("RGBA")
                rw, rh = im.size
                sc = max(w / rw, h / rh)
                nw, nh = int(rw * sc), int(rh * sc)
                im = im.resize((nw, nh), Image.Resampling.LANCZOS)
                return im.crop(((nw - w) // 2, (nh - h) // 2, (nw - w) // 2 + w, (nh - h) // 2 + h))
            except Exception:
                pass
    # Clean-room Windows 7 teal-cerulean Setup gradient fallback
    img = Image.new("RGBA", (w, h), (12, 68, 124, 255))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(8 * (1 - t) + 28 * t)
        g = int(50 * (1 - t) + 152 * t)
        b = int(98 * (1 - t) + 196 * t)
        d.line([(0, y), (w - 1, y)], fill=(r, g, b, 255))
    return img


def load_win7_logo(dark_text=False, max_w=270, max_h=56):
    """Load runtime-extracted transparent-ARGB basebrd.dll Windows 7 logo if available."""
    fname = "logo_dark.bmp" if dark_text else "logo_white.bmp"
    p = os.path.join(ASSETS_DIR, fname)
    if os.path.exists(p):
        try:
            im = Image.open(p).convert("RGBA")
            # Trim transparent padding
            bbox = im.getbbox()
            if bbox:
                im = im.crop(bbox)
            w, h = im.size
            sc = min(max_w / max(1, w), max_h / max(1, h), 1.0)
            if sc < 1.0:
                im = im.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.Resampling.LANCZOS)
            return im
        except Exception:
            pass
    return None


def draw_win7_logo(canvas, cx, cy, dark_text=False, max_w=260, max_h=52):
    """Paste genuine basebrd.dll Windows 7 logo centered at (cx, cy), or draw clean-room fallback."""
    logo = load_win7_logo(dark_text=dark_text, max_w=max_w, max_h=max_h)
    if logo is not None:
        lx = int(cx - logo.width // 2)
        ly = int(cy - logo.height // 2)
        canvas.paste(logo, (lx, ly), logo)
        return
    d = ImageDraw.Draw(canvas)
    col = (24, 34, 48, 255) if dark_text else (245, 250, 255, 255)
    f = get_font(22, False)
    txt = "Windows 7"
    bb = d.textbbox((0, 0), txt, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    # Draw clean 4-color flag + wordmark
    fx = cx - (tw + 32) // 2
    fy = cy - 11
    d.rectangle([fx, fy, fx + 9, fy + 9], fill=(235, 78, 42, 255))
    d.rectangle([fx + 11, fy, fx + 20, fy + 9], fill=(122, 188, 38, 255))
    d.rectangle([fx, fy + 11, fx + 9, fy + 20], fill=(38, 152, 232, 255))
    d.rectangle([fx + 11, fy + 11, fx + 20, fy + 20], fill=(246, 192, 24, 255))
    d.text((fx + 28, cy - th // 2 - 2), txt, font=f, fill=col)


def draw_setup_dialog(canvas, title="Install Windows", active_step=None, show_close=True):
    """
    Draw the authentic Windows 7 silver-glass Setup dialog frame onto a 640x480 top panel.
    Returns (inner_x0, inner_y0, inner_x1, inner_y1) of the white content area.
    """
    x0, y0, x1, y1 = 18, 16, 622, 464
    # Soft drop shadow
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 - 2, y0 - 1, x1 + 3, y1 + 4], radius=7, fill=(0, 14, 30, 145))
    sh = sh.filter(ImageFilter.GaussianBlur(5))
    canvas.alpha_composite(sh)

    # Outer frosted silver-glass frame
    frame = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame)
    fd.rounded_rectangle([x0, y0, x1, y1], radius=6, fill=(232, 239, 246, 236), outline=(28, 62, 96, 235), width=1)
    # Diagonal silver glare streaks in titlebar
    fd.polygon([(x0 + 110, y0 + 1), (x0 + 190, y0 + 1), (x0 + 165, y0 + 36), (x0 + 85, y0 + 36)], fill=(255, 255, 255, 95))
    fd.polygon([(x0 + 390, y0 + 1), (x0 + 460, y0 + 1), (x0 + 435, y0 + 36), (x0 + 365, y0 + 36)], fill=(255, 255, 255, 70))
    fd.rounded_rectangle([x0 + 1, y0 + 1, x1 - 1, y1 - 1], radius=5, outline=(255, 255, 255, 210), width=1)
    canvas.alpha_composite(frame)

    d = ImageDraw.Draw(canvas)
    # Titlebar icon + title
    if "Set Up" in title:
        # 4-color diamond OOBE icon
        ix, iy = x0 + 12, y0 + 10
        d.rectangle([ix, iy, ix + 5, iy + 5], fill=(232, 82, 42, 255))
        d.rectangle([ix + 7, iy, ix + 12, iy + 5], fill=(122, 188, 38, 255))
        d.rectangle([ix, iy + 7, ix + 5, iy + 12], fill=(38, 152, 232, 255))
        d.rectangle([ix + 7, iy + 7, ix + 12, iy + 12], fill=(246, 192, 24, 255))
    else:
        d.rounded_rectangle([x0 + 10, y0 + 9, x0 + 25, y0 + 24], radius=2, fill=(44, 132, 212, 255), outline=(22, 68, 118, 255), width=1)

    d.text((x0 + 32, y0 + 10), title, font=get_font(12, False), fill=(24, 34, 46, 255))

    if show_close:
        cx0, cy0, cx1, cy1 = x1 - 46, y0 + 2, x1 - 6, y0 + 21
        d.rounded_rectangle([cx0, cy0, cx1, cy1], radius=3, fill=(204, 72, 62, 225), outline=(145, 42, 36, 255), width=1)
        mx, my = (cx0 + cx1) // 2, (cy0 + cy1) // 2
        d.line([(mx - 4, my - 3), (mx + 4, my + 3)], fill=(255, 255, 255, 255), width=2)
        d.line([(mx - 4, my + 3), (mx + 4, my - 3)], fill=(255, 255, 255, 255), width=2)

    # Inner white wizard card
    ix0, iy0, ix1, iy1 = x0 + 7, y0 + 34, x1 - 7, y1 - 7
    d.rectangle([ix0, iy0, ix1, iy1], fill=(252, 252, 252, 255), outline=(145, 162, 178, 255), width=1)

    # Optional bottom step footer (NO green underline bars — clean Windows 7 text only!)
    if active_step in (1, 2):
        fy = iy1 - 30
        d.rectangle([ix0 + 1, fy, ix1 - 1, iy1 - 1], fill=(242, 245, 248, 255))
        d.line([(ix0 + 1, fy), (ix1 - 1, fy)], fill=(214, 220, 228, 255), width=1)
        c1 = (16, 72, 148, 255) if active_step == 1 else (130, 140, 152, 255)
        c2 = (16, 72, 148, 255) if active_step == 2 else (130, 140, 152, 255)
        d.text((ix0 + 16, fy + 8), "1  Collecting information", font=get_font(12, active_step == 1), fill=c1)
        d.text((ix0 + 205, fy + 8), "2  Installing Windows", font=get_font(12, active_step == 2), fill=c2)
        return (ix0, iy0, ix1, fy)

    return (ix0, iy0, ix1, iy1)


def draw_win7_button(canvas, rect, text, primary=False, disabled=False):
    x0, y0, x1, y1 = rect
    d = ImageDraw.Draw(canvas)
    if disabled:
        fill, border, fg = (238, 240, 242, 255), (190, 196, 204, 255), (150, 156, 164, 255)
    elif primary:
        fill, border, fg = (224, 238, 252, 255), (60, 127, 177, 255), (14, 26, 40, 255)
    else:
        fill, border, fg = (242, 244, 247, 255), (128, 138, 150, 255), (20, 28, 36, 255)
    d.rounded_rectangle([x0, y0, x1, y1], radius=3, fill=fill, outline=border, width=1)
    if not disabled:
        d.line([(x0 + 2, y0 + 1), (x1 - 2, y0 + 1)], fill=(255, 255, 255, 220), width=1)
    f = get_font(12, False)
    bb = d.textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text((x0 + (x1 - x0 - tw) // 2, y0 + (y1 - y0 - th) // 2 - 1), text, font=f, fill=fg)


def draw_aero_progress(canvas, rect, pct):
    """Draw authentic Windows 7 glossy green Aero progress bar."""
    x0, y0, x1, y1 = rect
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x0, y0, x1, y1], radius=2, fill=(232, 236, 238, 255), outline=(176, 184, 190, 255), width=1)
    pct = max(0.0, min(100.0, float(pct)))
    fw = int((x1 - x0 - 2) * (pct / 100.0))
    if fw > 2:
        mid = (y0 + y1) // 2
        d.rectangle([x0 + 1, y0 + 1, x0 + 1 + fw, mid], fill=(120, 224, 114, 255))
        d.rectangle([x0 + 1, mid, x0 + 1 + fw, y1 - 1], fill=(34, 186, 48, 255))
        d.line([(x0 + 2, y0 + 1), (x0 + fw, y0 + 1)], fill=(195, 248, 192, 255), width=1)


def draw_green_check(canvas, x, y):
    d = ImageDraw.Draw(canvas)
    d.line([(x, y + 6), (x + 4, y + 11), (x + 12, y + 1)], fill=(28, 158, 46, 255), width=3)


def draw_blue_arrow(canvas, x, y):
    d = ImageDraw.Draw(canvas)
    d.line([(x, y + 6), (x + 10, y + 6)], fill=(22, 112, 206, 255), width=3)
    d.polygon([(x + 13, y + 6), (x + 7, y + 1), (x + 7, y + 11)], fill=(22, 112, 206, 255))


def is_win7_iso(path):
    """Strictly verify ISO is a Windows 7 x64 ISO (rejects Win8/10/11 ISOs)."""
    if not os.path.isfile(path):
        return False
    try:
        out = subprocess.check_output(
            ["7z", "l", "-ba", path, "sources/install.wim", "sources/boot.wim"],
            stderr=subprocess.DEVNULL, timeout=8,
        ).decode("utf-8", "ignore").lower()
        if "install.wim" not in out or "boot.wim" not in out:
            return False

        # Read tiny metadata files (~100 bytes) directly from sources/ to confirm Windows 7 (build 7600/7601)
        cver = subprocess.run(
            ["7z", "e", "-so", path, "sources/cversion.ini"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6,
        ).stdout.decode("utf-8", "ignore").lower()
        idwb = subprocess.run(
            ["7z", "e", "-so", path, "sources/idwbinfo.txt"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6,
        ).stdout.decode("utf-8", "ignore").lower()

        is_w7 = ("win7" in idwb) or ("minclient=7600" in cver) or ("minclient=7601" in cver)
        if not is_w7:
            return False
        # Require x64 (amd64) if BuildArch is declared
        if "buildarch=" in idwb and "buildarch=amd64" not in idwb:
            return False
        return True
    except Exception:
        return False


USB_MNT_ROOT = "/run/rgds-usb-iso"


def mount_usb_partitions():
    """Auto-mount any connected USB partitions (/dev/sd*) under /run/rgds-usb-iso/<dev>."""
    os.makedirs(USB_MNT_ROOT, exist_ok=True)
    mounted = []
    # Find currently mounted devices so we don't double-mount
    already = set()
    try:
        out = subprocess.check_output(["findmnt", "-rn", "-o", "SOURCE,TARGET"], stderr=subprocess.DEVNULL).decode()
        for ln in out.splitlines():
            parts = ln.split(None, 1)
            if len(parts) == 2:
                already.add(parts[0])
                if parts[1].startswith(USB_MNT_ROOT):
                    # Unmount stale mount if device disappeared
                    if not os.path.exists(parts[0]):
                        subprocess.run(["umount", "-l", parts[1]], stderr=subprocess.DEVNULL)
                    else:
                        mounted.append(parts[1])
    except Exception:
        pass

    devs = sorted(glob.glob("/dev/sd[a-z][0-9]*") + glob.glob("/dev/sd[a-z]"))
    for dev in devs:
        if dev in already:
            continue
        # Skip whole disk if it has partitions
        if len(dev) == 8 and any(d.startswith(dev) and d != dev for d in devs):
            continue
        mp = os.path.join(USB_MNT_ROOT, os.path.basename(dev))
        os.makedirs(mp, exist_ok=True)
        if subprocess.run(["mountpoint", "-q", mp]).returncode == 0:
            mounted.append(mp)
            continue
        if subprocess.run(["mount", dev, mp], stderr=subprocess.DEVNULL).returncode == 0 or \
           subprocess.run(["mount", "-o", "ro", dev, mp], stderr=subprocess.DEVNULL).returncode == 0:
            mounted.append(mp)
    return mounted


def scan_win7_isos():
    """Auto-mount USB drives and scan USB, /boot, /var/lib/rgds-setup, /opt/rgds-xp, /media, /mnt for Win7 ISOs."""
    usb_mounts = mount_usb_partitions()
    search_dirs = usb_mounts + [
        "/boot/rgds-iso",
        "/boot",
        "/var/lib/rgds-setup",
        "/opt/rgds-xp",
        "/media",
        "/mnt",
        "/run/media",
    ]
    found = []
    seen = set()
    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        for root_d, dirs, files in os.walk(base):
            # Don't recurse too deep
            if root_d.count(os.sep) - base.count(os.sep) > 2:
                dirs[:] = []
                continue
            for fn in sorted(files):
                if fn.lower().endswith(".iso"):
                    fp = os.path.join(root_d, fn)
                    rp = os.path.realpath(fp)
                    if rp not in seen and is_win7_iso(fp):
                        seen.add(rp)
                        found.append(fp)
    return found


def in_rect(px, py, rect):
    x0, y0, x1, y1 = rect
    return x0 <= px <= x1 and y0 <= py <= y1


class Win7DualWindow:
    """Thin adapter over /usr/local/sbin/rgds-ui-common.py DualScreenWindow."""

    def __init__(self, title="Windows 7 Setup"):
        import importlib.util
        spec = importlib.util.spec_from_file_location("rgds_ui_common", "/usr/local/sbin/rgds-ui-common.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._win = mod.DualScreenWindow(title)
        self._queue = []

    def blit(self, img):
        self._win.blit_full(img)

    def poll_event(self, timeout=0.05):
        if not self._queue:
            for ev in self._win.poll_events(timeout):
                if ev[0] == "tap":
                    self._queue.append(("click", ev[1], ev[2]))
                elif ev[0] == "key":
                    self._queue.append(("key", ev[1]))
        return self._queue.pop(0) if self._queue else None

