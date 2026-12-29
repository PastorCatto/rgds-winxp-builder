#!/usr/bin/env python3
"""
Runtime XP Asset Extractor for Anbernic RG DS BYO-ISO Setup.

Runs ON-DEVICE at the end of Stage 1 once the user supplies their own
WindowsXPSP3.iso. Extracts zero-redistribution assets directly from I386/:
  1. NTOSKRNL.EX_ -> native 640x480 Windows XP Professional boot screen + 3-block
     blue scrolling bar + installs Plymouth theme `rgds-xp-boot`!
  2. WINNTBBU.DLL -> Stage 2 GUI Setup backdrop, logo, step bullets, 5 pulsing
     green dots, and authentic billboard strings JSON.
  3. OOBE media   -> NEWTOP8, NEWBTM8, NEWMARK8, MSLOGO, NEXTUP, BACKUP, SKIPUP,
     QMARK, CLICKERX.WAV, TITLE.WMA, INTRO.WMV.
  4. Fonts & Pics -> FRAMD, TAHOMA, TAHOMABD, TREBUCBD + BEACH, FROG, GUITAR,
     SOCCER, CHESS.
"""
import io
import json
import os
import shutil
import struct
import subprocess
import sys
from PIL import Image

OUT_ROOT = "/var/lib/rgds-setup/xp-assets"
PLYMOUTH_DIR = "/usr/share/plymouth/themes/rgds-xp-boot"

OOBE_ISO_FILES = [
    "I386/WINNTBBU.DLL",
    "I386/NTOSKRNL.EX_",
    "I386/NEWTOP8.JP_", "I386/NEWBTM8.JP_", "I386/NEWMARK8.JP_",
    "I386/MSLOGO.JP_", "I386/NEXTUP.JP_", "I386/NEXTOVER.JP_", "I386/NEXTDOWN.JP_",
    "I386/BACKUP.JP_", "I386/BACKOVER.JP_", "I386/BACKDOWN.JP_",
    "I386/SKIPUP.JP_", "I386/QMARK.GI_", "I386/MERLIN.GI_",
    "I386/CLICKERX.WA_", "I386/TITLE.WM_", "I386/INTRO.WM_",
    "I386/TAHOMA.TT_", "I386/TAHOMABD.TT_", "I386/FRAMD.TT_", "I386/TREBUC.TT_", "I386/TREBUCBD.TT_",
    "I386/BEACH.BM_", "I386/FROG.BM_", "I386/GUITAR.BM_", "I386/SOCCER.BM_", "I386/CHESS.BM_",
]


def parse_pe_resources(pe_bytes):
    pe_off = struct.unpack_from("<I", pe_bytes, 0x3C)[0]
    if pe_bytes[pe_off:pe_off + 4] != b"PE\x00\x00":
        raise ValueError("Not a valid PE binary")
    num_sec = struct.unpack_from("<H", pe_bytes, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", pe_bytes, pe_off + 20)[0]
    sec_off = pe_off + 24 + opt_sz

    sections = []
    rsrc_sec = None
    for i in range(num_sec):
        off = sec_off + i * 40
        name = pe_bytes[off:off + 8].rstrip(b"\x00").decode("latin1", "ignore")
        vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", pe_bytes, off + 8)
        sections.append((name, vaddr, rsize, rptr))
        if name == ".rsrc":
            rsrc_sec = (vaddr, rsize, rptr)
    if not rsrc_sec:
        return []
    _, _, rsrc_raw = rsrc_sec

    def rva_to_raw(rva):
        for _, va, rs, rp in sections:
            if va <= rva < va + rs:
                return rp + (rva - va)
        return None

    def walk(offset, path=()):
        n_named, n_id = struct.unpack_from("<HH", pe_bytes, rsrc_raw + offset + 12)
        cur = rsrc_raw + offset + 16
        out = []
        for _ in range(n_named + n_id):
            nid, dos = struct.unpack_from("<II", pe_bytes, cur)
            cur += 8
            key = nid if not (nid & 0x80000000) else "named"
            if dos & 0x80000000:
                out.extend(walk(dos & 0x7FFFFFFF, path + (key,)))
            else:
                drva, dsz = struct.unpack_from("<II", pe_bytes, rsrc_raw + dos)
                draw = rva_to_raw(drva)
                if draw is not None:
                    out.append((path + (key,), pe_bytes[draw:draw + dsz]))
        return out

    return walk(0)


def dib_to_image(blob):
    hdr_sz = struct.unpack_from("<I", blob, 0)[0]
    bpp = struct.unpack_from("<H", blob, 14)[0]
    clr_used = struct.unpack_from("<I", blob, 32)[0] if hdr_sz >= 40 else 0
    pal_sz = (clr_used if clr_used else (1 << bpp)) * 4 if bpp <= 8 else 0
    bf_off = 14 + hdr_sz + pal_sz
    bmp_bytes = struct.pack("<2sIHHI", b"BM", 14 + len(blob), 0, 0, bf_off) + blob
    return Image.open(io.BytesIO(bmp_bytes))


def extract_winntbbu(dll_path, dest_dir):
    os.makedirs(dest_dir, exist_ok=True)
    data = open(dll_path, "rb").read()
    strings = {}
    for path, blob in parse_pe_resources(data):
        rtype, rid = path[0], path[1]
        if rtype == 2 and isinstance(rid, int):
            try:
                im = dib_to_image(blob)
                im.save(os.path.join(dest_dir, f"bmp_{rid}.png"))
            except Exception:
                pass
        elif rtype == 6 and isinstance(rid, int):
            pos = 0
            idx = (rid - 1) * 16
            while pos + 2 <= len(blob):
                slen = struct.unpack_from("<H", blob, pos)[0]
                pos += 2
                if slen:
                    s = blob[pos:pos + slen * 2].decode("utf-16le", "replace")
                    strings[str(idx)] = s.replace("|", "")
                    pos += slen * 2
                idx += 1
    with open(os.path.join(dest_dir, "strings.json"), "w") as f:
        json.dump(strings, f, indent=2)


def extract_ntoskrnl_boot(exe_path, dest_dir, install_plymouth=True):
    os.makedirs(dest_dir, exist_ok=True)
    data = open(exe_path, "rb").read()

    # Locate Microsoft's exact 16-color BGR0 VGA boot palette inside ntoskrnl.exe
    idx = data.find(bytes([0x00, 0x00, 0x00, 0x00, 0x15, 0x1A, 0x20, 0x00]))
    if idx != -1:
        chunk = data[idx:idx + 64]
        pal = [(chunk[i * 4 + 2], chunk[i * 4 + 1], chunk[i * 4]) for i in range(16)]
    else:
        pal = [
            (0, 0, 0), (32, 26, 21), (70, 70, 70), (45, 62, 210),
            (83, 101, 1), (178, 53, 5), (126, 126, 126), (137, 146, 0),
            (94, 127, 252), (247, 107, 32), (141, 166, 255), (142, 220, 4),
            (243, 188, 27), (188, 188, 188), (252, 252, 252), (255, 255, 255),
        ]
    flat = [c for rgb in pal for c in rgb] + [0] * (768 - 48)

    bmps = {}
    for path, blob in parse_pe_resources(data):
        if path[0] == 2 and path[1] in (1, 4, 8):
            im = dib_to_image(blob)
            if im.mode == "P":
                im.putpalette(flat)
            rgb = im.convert("RGB")
            bmps[path[1]] = rgb
            rgb.save(os.path.join(dest_dir, f"boot_bmp_{path[1]}.png"))

    if 1 not in bmps or 8 not in bmps:
        raise RuntimeError("Missing expected boot bitmaps (1, 8) in ntoskrnl.exe")

    bg = bmps[1]

    if install_plymouth and os.geteuid() == 0:
        os.makedirs(PLYMOUTH_DIR, exist_ok=True)
        bg.save(os.path.join(PLYMOUTH_DIR, "boot_bg.png"))
        bmps[8].save(os.path.join(PLYMOUTH_DIR, "boot_bar.png"))

        with open(os.path.join(PLYMOUTH_DIR, "rgds-xp-boot.plymouth"), "w") as f:
            f.write(
                "[Plymouth Theme]\n"
                "Name=RG DS Windows XP Professional Boot (bootvid)\n"
                "Description=Authentic stepped 12FPS bootvid XP boot animation extracted at runtime from user ISO\n"
                "ModuleName=script\n\n"
                "[script]\n"
                f"ImageDir={PLYMOUTH_DIR}\n"
                f"ScriptFile={PLYMOUTH_DIR}/rgds-xp-boot.script\n"
            )
        # Authentic Windows XP bootvid.dll / xfce-winxp-tc whistler.script timing & geometry:
        # 7 FPS VGA fade-in (18 steps), then 12 FPS discrete 8px chunk-by-chunk stepping!
        with open(os.path.join(PLYMOUTH_DIR, "rgds-xp-boot.script"), "w") as f:
            f.write("""# Authentic Windows XP bootvid.dll Plymouth script (xfce-winxp-tc whistler timing)
Window.SetBackgroundTopColor(0.0, 0.0, 0.0);
Window.SetBackgroundBottomColor(0.0, 0.0, 0.0);

x_factor = Window.GetWidth()  / 640;
y_factor = Window.GetHeight() / 480;

fun scaled_x(v) { return v * x_factor; }
fun scaled_y(v) { return v * y_factor; }
fun scale_img(img) {
    if (x_factor == 1 && y_factor == 1) return img;
    return img.Scale(scaled_x(img.GetWidth()), scaled_y(img.GetHeight()));
}

splash_image = scale_img(Image("boot_bg.png"));
chunks_image = Image("boot_bar.png");

for (i = 0; i < 3; i++) {
    chunk_images[i] = scale_img(chunks_image.Crop(i * 8, 0, 6, 9));
    chunk[i] = Sprite();
    chunk[i].SetImage(chunk_images[i]);
    chunk[i].SetOpacity(0.0);
}

splash = Sprite();
splash.SetImage(splash_image);
splash.SetOpacity(0.0);
splash.SetPosition(0, 0, 0);

frame = 0;
fade_steps = 18;

bound_low     = scaled_x(259);
bound_high    = scaled_x(377);
chunk_start_x = scaled_x(235);
chunk_start_y = scaled_y(354);
chunk_step    = scaled_x(8);
loop_steps    = 20;

fun refresh_callback_looping() {
    chunk_origin_x = chunk_start_x + ((frame % loop_steps) * chunk_step);
    for (i = 0; i < 3; i++) {
        this_chunk_x = chunk_origin_x + (chunk_step * i);
        chunk[i].SetPosition(this_chunk_x, chunk_start_y, 1);
        if (this_chunk_x >= bound_low && this_chunk_x <= bound_high) {
            chunk[i].SetOpacity(1.0);
        } else {
            chunk[i].SetOpacity(0.0);
        }
    }
    frame++;
}

fun refresh_callback_fade_in() {
    fade_opacity = (frame % fade_steps) / fade_steps;
    splash.SetOpacity(fade_opacity);
    frame++;
    if (frame >= fade_steps) {
        splash.SetOpacity(1.0);
        frame = 0;
        Plymouth.SetRefreshRate(12);
        Plymouth.SetRefreshFunction(refresh_callback_looping);
    }
}

if (Plymouth.GetMode() == "boot" || Plymouth.GetMode() == "resume") {
    Plymouth.SetRefreshRate(7);
    Plymouth.SetRefreshFunction(refresh_callback_fade_in);
} else {
    splash.SetOpacity(1.0);
    Plymouth.SetRefreshRate(12);
    Plymouth.SetRefreshFunction(refresh_callback_looping);
}
""")
        # Update plymouthd.conf directly and rebuild initramfs (uInitrd)
        os.makedirs("/etc/plymouth", exist_ok=True)
        with open("/etc/plymouth/plymouthd.conf", "w") as pf:
            pf.write("[Daemon]\nTheme=rgds-xp-boot\nShowDelay=0\nDeviceTimeout=8\n")
        if shutil.which("plymouth-set-default-theme"):
            subprocess.run(["plymouth-set-default-theme", "-R", "rgds-xp-boot"], check=False)
        elif shutil.which("update-initramfs"):
            subprocess.run(["update-initramfs", "-u"], check=False)


def main():
    if len(sys.argv) < 2:
        print("Usage: rgds-extract-xp-assets.py <path-to-WindowsXPSP3.iso> [output-dir]", file=sys.stderr)
        sys.exit(2)
    iso = sys.argv[1]
    out_root = sys.argv[2] if len(sys.argv) >= 3 else OUT_ROOT
    no_plymouth = "--no-plymouth" in sys.argv

    raw_dir = os.path.join(out_root, "raw")
    oobe_dir = os.path.join(out_root, "oobe")
    bbu_dir = os.path.join(out_root, "winntbbu")
    boot_dir = os.path.join(out_root, "boot")
    fonts_dir = os.path.join(out_root, "fonts")
    pics_dir = os.path.join(out_root, "pics")
    for d in (raw_dir, oobe_dir, bbu_dir, boot_dir, fonts_dir, pics_dir):
        os.makedirs(d, exist_ok=True)

    print(f"[1/4] Extracting compressed setup/OOBE/boot files from {iso}...")
    cmd = ["7z", "e", "-y", f"-o{raw_dir}", iso] + OOBE_ISO_FILES
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)

    print("[2/4] Decompressing MS-CAB files via cabextract...")
    for fn in sorted(os.listdir(raw_dir)):
        src = os.path.join(raw_dir, fn)
        up = fn.upper()
        if not up.endswith("_"):
            continue
        if up.endswith(".TT_"):
            target = fonts_dir
        elif up.endswith(".BM_"):
            target = pics_dir
        elif up == "NTOSKRNL.EX_":
            target = boot_dir
        else:
            target = oobe_dir
        subprocess.run(["cabextract", "-q", "-L", "-d", target, src], check=False)

    print("[3/4] Extracting WINNTBBU.DLL bitmaps & billboard strings...")
    bbu_dll = os.path.join(raw_dir, "WINNTBBU.DLL")
    if os.path.exists(bbu_dll):
        extract_winntbbu(bbu_dll, bbu_dir)

    print("[4/4] Extracting native 640x480 Windows XP boot animation from NTOSKRNL.EX_...")
    ntos = os.path.join(boot_dir, "ntoskrnl.exe")
    if os.path.exists(ntos):
        extract_ntoskrnl_boot(ntos, boot_dir, install_plymouth=(not no_plymouth))

    # Clean up compressed raw intermediates to save space
    shutil.rmtree(raw_dir, ignore_errors=True)
    print(f"Done! Runtime XP assets extracted to {out_root}")


if __name__ == "__main__":
    main()
