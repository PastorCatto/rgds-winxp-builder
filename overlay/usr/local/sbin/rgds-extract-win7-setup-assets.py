#!/usr/bin/env python3
"""
Clean-room runtime Windows 7 Setup & OOBE asset extractor for Anbernic RG DS.

Extracts genuine Microsoft Setup bitmaps, Windows 7 logos, wallpaper, and the
105-frame Windows 7 boot orb animation directly from the user's BYO Windows 7
SP1 x64 ISO at runtime into /var/lib/rgds-setup/win7-assets/ and
/usr/share/plymouth/themes/rgds-win7-boot/.

ZERO Microsoft files are ever shipped in the distributable image.

Usage:
  rgds-extract-win7-setup-assets.py --fast  <iso_path>   # ~0.3s: spwizimg.dll + background_cli.bmp
  rgds-extract-win7-setup-assets.py --boot  <iso_path>   # boot.wim -> bootres.dll -> 105-frame Plymouth theme
  rgds-extract-win7-setup-assets.py --oobe  <assets_dir> # basebrd.dll + img0.jpg + oobe/background.bmp
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from PIL import Image

OUT_DIR = "/var/lib/rgds-setup/win7-assets"
PLYMOUTH_DIR = "/usr/share/plymouth/themes/rgds-win7-boot"


def extract_pe_bitmaps(dll_path, target_ids=None):
    """Pure-Python PE .rsrc RT_BITMAP (type 2) extractor. Returns {res_id: bmp_bytes}."""
    data = open(dll_path, "rb").read()
    if data[:2] != b"MZ":
        return {}
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_off:pe_off + 4] != b"PE\x00\x00":
        return {}
    num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", data, pe_off + 20)[0]
    sec_off = pe_off + 24 + opt_sz

    rsrc_va = rsrc_raw = rsrc_sz = 0
    for i in range(num_sec):
        off = sec_off + i * 40
        name = data[off:off + 8].rstrip(b"\x00")
        vsz, va, rsz, raw = struct.unpack_from("<IIII", data, off + 8)
        if name == b".rsrc":
            rsrc_va, rsrc_raw, rsrc_sz = va, raw, rsz
            break
    if not rsrc_raw:
        return {}

    def read_dir(dir_off):
        n_named, n_id = struct.unpack_from("<HH", data, rsrc_raw + dir_off + 12)
        entries = []
        pos = rsrc_raw + dir_off + 16
        for _ in range(n_named + n_id):
            name_or_id, sub_off = struct.unpack_from("<II", data, pos)
            pos += 8
            entries.append((name_or_id, sub_off))
        return entries

    results = {}
    for type_id, type_sub in read_dir(0):
        if type_id != 2 or not (type_sub & 0x80000000):
            continue
        for res_id, res_sub in read_dir(type_sub & 0x7FFFFFFF):
            if target_ids is not None and res_id not in target_ids:
                continue
            if not (res_sub & 0x80000000):
                continue
            langs = read_dir(res_sub & 0x7FFFFFFF)
            if not langs:
                continue
            _, data_entry_off = langs[0]
            rva, sz = struct.unpack_from("<II", data, rsrc_raw + data_entry_off)
            raw_off = rsrc_raw + (rva - rsrc_va)
            dib = data[raw_off:raw_off + sz]
            if len(dib) < 40:
                continue
            hdr_sz = struct.unpack_from("<I", dib, 0)[0]
            bpp = struct.unpack_from("<H", dib, 14)[0]
            clr_used = struct.unpack_from("<I", dib, 32)[0]
            palette_sz = (clr_used if clr_used else (1 << bpp)) * 4 if bpp <= 8 else 0
            px_off = 14 + hdr_sz + palette_sz
            bfh = struct.pack("<2sIHHI", b"BM", 14 + len(dib), 0, 0, px_off)
            results[res_id] = bfh + dib
    return results


def _run_7z(args):
    exe = shutil.which("7z") or shutil.which("7zz") or "7z"
    return subprocess.run([exe] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def extract_fast(iso_path):
    """Extract spwizimg.dll (BMP 517 bg, BMP 516 frame) & background_cli.bmp directly from ISO root (~0.3s)."""
    os.makedirs(OUT_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rgds-w7fast-") as td:
        _run_7z(["e", "-y", f"-o{td}", iso_path, "sources/spwizimg.dll", "sources/background_cli.bmp"])
        spwiz = os.path.join(td, "spwizimg.dll")
        if os.path.exists(spwiz):
            bmps = extract_pe_bitmaps(spwiz, target_ids={516, 517})
            if 517 in bmps:
                open(os.path.join(OUT_DIR, "spwiz_bg.bmp"), "wb").write(bmps[517])
            if 516 in bmps:
                open(os.path.join(OUT_DIR, "spwiz_frame.bmp"), "wb").write(bmps[516])
        bg_cli = os.path.join(td, "background_cli.bmp")
        if os.path.exists(bg_cli):
            shutil.copy2(bg_cli, os.path.join(OUT_DIR, "background_cli.bmp"))
    return os.path.exists(os.path.join(OUT_DIR, "spwiz_bg.bmp")) or os.path.exists(os.path.join(OUT_DIR, "background_cli.bmp"))


def extract_boot_orb(iso_path):
    """Extract genuine 105-frame Windows 7 boot orb from sources/boot.wim -> bootres.dll -> Plymouth theme."""
    os.makedirs(PLYMOUTH_DIR, exist_ok=True)
    disk_tmp = "/var/lib/rgds-setup/tmp"
    os.makedirs(disk_tmp, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rgds-w7boot-", dir=disk_tmp) as td:
        if not _run_7z(["e", "-y", f"-o{td}", iso_path, "sources/boot.wim"]):
            return False
        boot_wim = os.path.join(td, "boot.wim")
        if not os.path.exists(boot_wim):
            return False
        # bootres.dll lives at 1/Windows/System32/bootres.dll inside sources/boot.wim
        _run_7z(["e", "-y", f"-o{td}", boot_wim,
                 "1/Windows/System32/bootres.dll",
                 "2/Windows/System32/bootres.dll",
                 "Windows/System32/bootres.dll",
                 "1/Windows/Boot/Resources/bootres.dll",
                 "2/Windows/Boot/Resources/bootres.dll"])
        bootres = os.path.join(td, "bootres.dll")
        if not os.path.exists(bootres):
            return False
        # Extract embedded WIM resource (RC_DATA) or activity.bmp directly via 7z
        wim_dir = os.path.join(td, "res")
        os.makedirs(wim_dir, exist_ok=True)
        _run_7z(["x", "-y", f"-o{wim_dir}", bootres])
        activity = None
        for root_d, _, files in os.walk(wim_dir):
            for f in files:
                fp = os.path.join(root_d, f)
                if f.lower() == "activity.bmp":
                    activity = fp
                    break
                # Sometimes 7z extracts the nested WIM as .rsrc/RCDATA/1
                if f in ("1", "BOOTRES.WIM") or fp.endswith(".wim"):
                    sub = os.path.join(td, "sub")
                    os.makedirs(sub, exist_ok=True)
                    _run_7z(["e", "-y", f"-o{sub}", fp, "activity.bmp"])
                    cand = os.path.join(sub, "activity.bmp")
                    if os.path.exists(cand):
                        activity = cand
                        break
            if activity:
                break
        if not activity or not os.path.exists(activity):
            return False

        # Slice 200x21000 vertical strip into 105 frames (200x200 each)
        strip = Image.open(activity).convert("RGBA")
        sw, sh = strip.size
        frame_sz = sw
        n_frames = max(1, sh // frame_sz)
        for i in range(n_frames):
            fr = strip.crop((0, i * frame_sz, frame_sz, (i + 1) * frame_sz))
            fr.save(os.path.join(PLYMOUTH_DIR, f"orb-{i:03d}.png"), "PNG")

        # Render crisp "Starting Windows" caption PNG
        cap = Image.new("RGBA", (320, 48), (0, 0, 0, 0))
        from PIL import ImageDraw, ImageFont
        d = ImageDraw.Draw(cap)
        font = None
        for fp in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
            if os.path.exists(fp):
                font = ImageFont.truetype(fp, 24)
                break
        text = "Starting Windows"
        bbox = d.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        d.text(((320 - tw) // 2, 8), text, font=font, fill=(235, 240, 245, 255))
        cap.save(os.path.join(PLYMOUTH_DIR, "starting.png"), "PNG")

        # Write Plymouth theme descriptor + script (centered on top 640x480 screen, black bottom)
        with open(os.path.join(PLYMOUTH_DIR, "rgds-win7-boot.plymouth"), "w") as f:
            f.write(
                "[Plymouth Theme]\n"
                "Name=RG DS Windows 7 Boot\n"
                "Description=Runtime-extracted Windows 7 glowing orb boot animation\n"
                "ModuleName=script\n\n"
                "[script]\n"
                f"ImageDir={PLYMOUTH_DIR}\n"
                f"ScriptFile={PLYMOUTH_DIR}/rgds-win7-boot.script\n"
            )
        with open(os.path.join(PLYMOUTH_DIR, "rgds-win7-boot.script"), "w") as f:
            f.write(f"""Window.SetBackgroundTopColor(0, 0, 0);
Window.SetBackgroundBottomColor(0, 0, 0);

num_frames = {n_frames};
for (i = 0; i < num_frames; i++) {{
    idx = i;
    if (i < 10) s = "00" + i;
    else if (i < 100) s = "0" + i;
    else s = "" + i;
    orb_imgs[i] = Image("orb-" + s + ".png");
}}

sw = Window.GetWidth();
sh = Window.GetHeight();
// Top 640x480 panel center (or single screen center)
panel_h = (sh >= 640) ? (sh / 2) : sh;
cx = sw / 2;
cy = panel_h / 2 - 20;

orb_sprite = Sprite(orb_imgs[0]);
orb_sprite.SetPosition(cx - orb_imgs[0].GetWidth() / 2, cy - orb_imgs[0].GetHeight() / 2, 10);

cap_img = Image("starting.png");
cap_sprite = Sprite(cap_img);
cap_sprite.SetPosition(cx - cap_img.GetWidth() / 2, cy + orb_imgs[0].GetHeight() / 2 + 12, 10);

frame = 0;
loop_start = {min(60, max(0, n_frames - 45))};
fun refresh_callback() {{
    orb_sprite.SetImage(orb_imgs[frame]);
    frame++;
    if (frame >= num_frames) frame = loop_start;
}}
Plymouth.SetRefreshFunction(refresh_callback);
""")
    return True


def extract_oobe_assets(assets_root):
    """Extract genuine basebrd.dll logos (120 white-text, 121 dark-text), img0.jpg, and oobe/background.bmp."""
    os.makedirs(OUT_DIR, exist_ok=True)
    # Find basebrd.dll (w4w extract-win7 places it at branding/basebrd.dll)
    for rel in ("branding/basebrd.dll", "Windows/Branding/Basebrd/basebrd.dll", "Windows/Branding/BaseBrd/basebrd.dll"):
        p = os.path.join(assets_root, rel)
        if os.path.exists(p):
            bmps = extract_pe_bitmaps(p, target_ids={120, 121, 122, 123})
            for rid, fname in ((120, "logo_white.bmp"), (121, "logo_dark.bmp"), (122, "logo_white_sm.bmp"), (123, "logo_dark_sm.bmp")):
                if rid in bmps:
                    open(os.path.join(OUT_DIR, fname), "wb").write(bmps[rid])
            break
    # Copy official Windows 7 Harmony wallpaper & OOBE background
    for rel, dst in (
        ("web/img0.jpg", "img0.jpg"),
        ("Windows/Web/Wallpaper/Windows/img0.jpg", "img0.jpg"),
        ("Windows/System32/oobe/background.bmp", "oobe_bg.bmp"),
    ):
        p = os.path.join(assets_root, rel)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(OUT_DIR, dst))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", help="Windows 7 ISO path for fast Setup UI extraction")
    ap.add_argument("--boot", help="Windows 7 ISO path for 105-frame boot orb Plymouth extraction")
    ap.add_argument("--oobe", help="Extracted assets-win7 root directory for logos & wallpaper")
    args = ap.parse_args()
    ok = True
    if args.fast:
        ok = extract_fast(args.fast) and ok
    if args.boot:
        ok = extract_boot_orb(args.boot) and ok
    if args.oobe:
        ok = extract_oobe_assets(args.oobe) and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
