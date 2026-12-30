#!/usr/bin/env python3
"""
Shared Windows 7 Aero Glass On-Screen Keyboard (osk.exe) Renderer.

Renders the authentic Windows 7 Aero Glass On-Screen Keyboard (osk.exe):
- 2/3 height of a 640x480 screen (640x320, docked at bottom y=160..480)
- Translucent blurred Aero glass window frame + diagonal Aero glare
- "On-Screen Keyboard" titlebar with tiny keyboard icon + Aero Min/Max/Close buttons
- Jet-black glossy sculpted keys floating directly over blurred Aero glass so the
  Windows 7 wallpaper shines through the gaps between keys
- Crisp white top-left key legends, dual symbol/number keys, 4-pane Windows flag,
  Enter return arrow, and silver-frosted hover/active glow

Used identically by BOTH:
  1. Desktop & Greeter OSK (/usr/local/bin/rgds-osk.py --theme win7)
  2. Stage 3 Windows 7 OOBE (/usr/local/sbin/rgds-win7-stage3.py)
"""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# Authentic Windows 7 osk.exe 5-row layout tuned for 640x320 touch ergonomics.
# Tuple format: (label, shifted_label, keysym, width_units, kind)
# kind in ("char", "dual", "mod", "win", "enter", "space", "arrow", "options")
WIN7_OSK_ROWS = [
    [
        ("Esc", "Esc", "Escape", 1.15, "mod"),
        ("1", "!", "1", 1.0, "dual"),
        ("2", "@", "2", 1.0, "dual"),
        ("3", "#", "3", 1.0, "dual"),
        ("4", "$", "4", 1.0, "dual"),
        ("5", "%", "5", 1.0, "dual"),
        ("6", "^", "6", 1.0, "dual"),
        ("7", "&", "7", 1.0, "dual"),
        ("8", "*", "8", 1.0, "dual"),
        ("9", "(", "9", 1.0, "dual"),
        ("0", ")", "0", 1.0, "dual"),
        ("-", "_", "minus", 1.0, "dual"),
        ("=", "+", "equal", 1.0, "dual"),
        ("Bksp", "Bksp", "BackSpace", 1.85, "mod"),
    ],
    [
        ("Tab", "Tab", "Tab", 1.5, "mod"),
        ("q", "Q", "q", 1.0, "char"),
        ("w", "W", "w", 1.0, "char"),
        ("e", "E", "e", 1.0, "char"),
        ("r", "R", "r", 1.0, "char"),
        ("t", "T", "t", 1.0, "char"),
        ("y", "Y", "y", 1.0, "char"),
        ("u", "U", "u", 1.0, "char"),
        ("i", "I", "i", 1.0, "char"),
        ("o", "O", "o", 1.0, "char"),
        ("p", "P", "p", 1.0, "char"),
        ("[", "{", "bracketleft", 1.0, "dual"),
        ("]", "}", "bracketright", 1.0, "dual"),
        ("\\", "|", "backslash", 1.5, "dual"),
    ],
    [
        ("Caps", "Caps", "Caps_Lock", 1.75, "mod"),
        ("a", "A", "a", 1.0, "char"),
        ("s", "S", "s", 1.0, "char"),
        ("d", "D", "d", 1.0, "char"),
        ("f", "F", "f", 1.0, "char"),
        ("g", "G", "g", 1.0, "char"),
        ("h", "H", "h", 1.0, "char"),
        ("j", "J", "j", 1.0, "char"),
        ("k", "K", "k", 1.0, "char"),
        ("l", "L", "l", 1.0, "char"),
        (";", ":", "semicolon", 1.0, "dual"),
        ("'", "\"", "apostrophe", 1.0, "dual"),
        ("Enter", "Enter", "Return", 2.25, "enter"),
    ],
    [
        ("Shift", "Shift", "Shift_L", 2.15, "mod"),
        ("z", "Z", "z", 1.0, "char"),
        ("x", "X", "x", 1.0, "char"),
        ("c", "C", "c", 1.0, "char"),
        ("v", "V", "v", 1.0, "char"),
        ("b", "B", "b", 1.0, "char"),
        ("n", "N", "n", 1.0, "char"),
        ("m", "M", "m", 1.0, "char"),
        (",", "<", "comma", 1.0, "dual"),
        (".", ">", "period", 1.0, "dual"),
        ("/", "?", "slash", 1.0, "dual"),
        ("Shift", "Shift", "Shift_L", 1.35, "mod"),
        ("^", "^", "Up", 0.95, "arrow"),
        ("Del", "Del", "Delete", 1.05, "mod"),
    ],
    [
        ("Ctrl", "Ctrl", "Control_L", 1.25, "mod"),
        ("Win", "Win", "Super_L", 1.05, "win"),
        ("Alt", "Alt", "Alt_L", 1.1, "mod"),
        (" ", " ", "space", 5.55, "space"),
        ("Alt", "Alt", "Alt_L", 1.05, "mod"),
        ("Ctrl", "Ctrl", "Control_L", 1.05, "mod"),
        ("<", "<", "Left", 0.95, "arrow"),
        ("v", "v", "Down", 0.95, "arrow"),
        (">", ">", "Right", 0.95, "arrow"),
        ("Options", "Options", "__options__", 1.6, "options"),
    ],
]

_FONT_CACHE = {}


def _font(size, bold=False):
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


def _draw_win_flag(draw, x, y, s=12):
    p = s // 2
    c = (245, 250, 255, 245)
    draw.polygon([(x, y + 1), (x + p - 1, y), (x + p - 1, y + p - 1), (x, y + p)], fill=c)
    draw.polygon([(x + p + 1, y), (x + s, y + 1), (x + s, y + p), (x + p + 1, y + p - 1)], fill=c)
    draw.polygon([(x, y + p + 1), (x + p - 1, y + p + 1), (x + p - 1, y + s), (x, y + s - 1)], fill=c)
    draw.polygon([(x + p + 1, y + p + 1), (x + s, y + p + 1), (x + s, y + s - 1), (x + p + 1, y + s)], fill=c)


def _find_win7_wallpaper():
    candidates = [
        "/var/lib/rgds-setup/win7-assets/img0.jpg",
        "/var/lib/rgds-setup/win7-assets/oobe_bg.bmp",
        "/var/lib/rgds-setup/win7-assets/spwiz_bg.bmp",
        "/usr/share/rgds/win7-wallpaper.jpg",
    ]
    # Also check user's staged Win4Wine assets if present
    home = os.path.expanduser("~")
    candidates.append(os.path.join(home, "win4wine/.local/assets-win7/Windows/Web/Wallpaper/Windows/img0.jpg"))
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def make_default_win7_backdrop(w=640, h=320, crop_bottom=True):
    """Build a crisp blurred Windows 7 blue glass backdrop (from img0.jpg if available)."""
    wp = _find_win7_wallpaper()
    if wp:
        try:
            raw = Image.open(wp).convert("RGBA")
            rw, rh = raw.size
            scale = max(640 / rw, 480 / rh)
            nw, nh = int(rw * scale), int(rh * scale)
            raw = raw.resize((nw, nh), Image.Resampling.LANCZOS)
            full = raw.crop(((nw - 640) // 2, (nh - 480) // 2, (nw - 640) // 2 + 640, (nh - 480) // 2 + 480))
            if crop_bottom and h < 480:
                sub = full.crop((0, 480 - h, w, 480))
            else:
                sub = full.resize((w, h), Image.Resampling.LANCZOS)
            return sub
        except Exception:
            pass
    # Clean-room cerulean Windows 7 gradient fallback
    img = Image.new("RGBA", (w, h), (14, 78, 138, 255))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(12 * (1 - t) + 28 * t)
        g = int(78 * (1 - t) + 148 * t)
        b = int(146 * (1 - t) + 214 * t)
        d.line([(0, y), (w - 1, y)], fill=(r, g, b, 255))
    return img


class AeroOSKRenderer:
    """Fast cached Windows 7 Aero Glass On-Screen Keyboard renderer (640x320 default)."""

    def __init__(self, width=640, height=320, greeter_mode=False, oobe_mode=False,
                 backdrop_img=None, transparent_glass=False):
        self.w = width
        self.h = height
        self.greeter_mode = greeter_mode
        self.oobe_mode = oobe_mode
        self.transparent_glass = transparent_glass
        self.title_h = 26
        self.wx0, self.wy0 = 3, 2
        self.wx1, self.wy1 = width - 3, height - 3

        # Caption buttons (top-right)
        bx_close = self.wx1 - 42
        bx_max = bx_close - 26
        bx_min = bx_max - 26
        by0, by1 = self.wy0 + 1, self.wy0 + 19
        self.close_rect = (bx_close, by0, 38, by1 - by0)
        self.max_rect = (bx_max, by0, 25, by1 - by0)   # Trackpad toggle in desktop mode
        self.min_rect = (bx_min, by0, 25, by1 - by0)   # Top/Bottom flip in desktop mode

        self.keys = []
        self._build_layout()
        self._base_frame = self._build_glass_frame(backdrop_img)
        self._normal_key_cache = {}
        self._active_key_cache = {}

    def _build_layout(self):
        self.keys = []
        kx0, ky0 = self.wx0 + 7, self.wy0 + self.title_h + 3
        avail_w = (self.wx1 - 7) - kx0
        avail_h = (self.wy1 - 7) - ky0
        gap_x, gap_y = 4, 4
        row_h = (avail_h - gap_y * (len(WIN7_OSK_ROWS) - 1)) / len(WIN7_OSK_ROWS)

        for r_idx, row in enumerate(WIN7_OSK_ROWS):
            total_u = sum(item[3] for item in row)
            usable_w = avail_w - gap_x * (len(row) - 1)
            y0 = int(round(ky0 + r_idx * (row_h + gap_y)))
            y1 = int(round(ky0 + r_idx * (row_h + gap_y) + row_h))
            cx = float(kx0)
            for lbl, slbl, ksym, units, kind in row:
                kw = usable_w * (units / total_u)
                x0 = int(round(cx))
                x1 = int(round(cx + kw))
                self.keys.append({
                    "x": x0, "y": y0, "w": max(18, x1 - x0), "h": max(24, y1 - y0),
                    "lbl": lbl, "slbl": slbl, "ksym": ksym, "kind": kind,
                })
                cx += kw + gap_x

    def _build_glass_frame(self, backdrop_img):
        w, h = self.w, self.h
        wx0, wy0, wx1, wy1 = self.wx0, self.wy0, self.wx1, self.wy1
        ww, wh = wx1 - wx0, wy1 - wy0

        if self.transparent_glass:
            # True 32-bit ARGB translucent Aero glass (for live composited Win7 desktop!)
            base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glass)
            for y in range(wy0, wy1):
                t = (y - wy0) / max(1, wh - 1)
                r = int(95 * (1 - t) + 32 * t)
                g = int(178 * (1 - t) + 115 * t)
                b = int(240 * (1 - t) + 195 * t)
                a = int(162 * (1 - t) + 140 * t)
                gd.line([(wx0, y), (wx1, y)], fill=(r, g, b, a))
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle([wx0, wy0, wx1, wy1], radius=6, fill=255)
            base.paste(glass, (0, 0), mask)
        else:
            # Blurred Windows 7 wallpaper backdrop composited inside Aero glass frame
            bg = backdrop_img.copy().convert("RGBA") if backdrop_img is not None else make_default_win7_backdrop(w, h)
            if bg.size != (w, h):
                bg = bg.resize((w, h), Image.Resampling.LANCZOS)
            blur_bg = bg.filter(ImageFilter.GaussianBlur(8))
            glass_tint = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            gt = ImageDraw.Draw(glass_tint)
            for y in range(wy0, wy1):
                t = (y - wy0) / max(1, wh - 1)
                r = int(112 * (1 - t) + 36 * t)
                g = int(192 * (1 - t) + 124 * t)
                b = int(246 * (1 - t) + 204 * t)
                a = int(132 * (1 - t) + 108 * t)
                gt.line([(wx0, y), (wx1, y)], fill=(r, g, b, a))
            comp = Image.alpha_composite(blur_bg, glass_tint)
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle([wx0, wy0, wx1, wy1], radius=6, fill=255)
            base = bg
            base.paste(comp, (0, 0), mask)

        # Diagonal Aero glass reflection streaks + top specular highlight
        glare = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glare)
        gd.polygon([(wx0 + 70, wy0), (wx0 + 185, wy0), (wx0 + 45, wy1), (wx0 - 15, wy1)], fill=(255, 255, 255, 38))
        gd.polygon([(wx0 + 215, wy0), (wx0 + 260, wy0), (wx0 + 125, wy1), (wx0 + 95, wy1)], fill=(255, 255, 255, 22))
        gd.polygon([(wx0 + 420, wy0), (wx0 + 505, wy0), (wx0 + 375, wy1), (wx0 + 315, wy1)], fill=(255, 255, 255, 26))
        gd.rectangle([wx0 + 1, wy0 + 1, wx1 - 1, wy0 + 13], fill=(255, 255, 255, 36))
        glare = glare.filter(ImageFilter.GaussianBlur(2))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([wx0, wy0, wx1, wy1], radius=6, fill=255)
        base = Image.alpha_composite(base, Image.composite(glare, Image.new("RGBA", (w, h), (0, 0, 0, 0)), mask))

        # Outer & inner Aero glass frame borders + titlebar
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rounded_rectangle([wx0, wy0, wx1, wy1], radius=6, outline=(18, 52, 86, 230), width=1)
        d.rounded_rectangle([wx0 + 1, wy0 + 1, wx1 - 1, wy1 - 1], radius=5, outline=(225, 245, 255, 195), width=1)

        # Tiny OSK icon + glowing "On-Screen Keyboard" title
        ix, iy = wx0 + 8, wy0 + 6
        d.rounded_rectangle([ix, iy, ix + 15, iy + 11], radius=2, fill=(230, 240, 250, 225), outline=(45, 75, 105, 220), width=1)
        for kx in range(ix + 2, ix + 13, 3):
            d.rectangle([kx, iy + 2, kx + 1, iy + 4], fill=(40, 60, 85, 230))
            d.rectangle([kx, iy + 6, kx + 1, iy + 8], fill=(40, 60, 85, 230))

        ft = _font(11, False)
        title = "On-Screen Keyboard"
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            d.text((wx0 + 29 + dx, wy0 + 5 + dy), title, font=ft, fill=(255, 255, 255, 145))
        d.text((wx0 + 29, wy0 + 5), title, font=ft, fill=(10, 22, 36, 245))

        # Aero Caption Buttons (Min = Top/Bot flip, Max = Pad, Close = Hide)
        if not self.oobe_mode:
            mx, my, mw, mh = self.min_rect
            d.rounded_rectangle([mx, my, mx + mw, my + mh], radius=2, fill=(210, 235, 255, 85), outline=(255, 255, 255, 155), width=1)
            d.line([(mx + 8, my + mh - 5), (mx + mw - 8, my + mh - 5)], fill=(255, 255, 255, 240), width=2)

            xx, xy, xw, xh = self.max_rect
            d.rounded_rectangle([xx, xy, xx + xw, xy + xh], radius=2, fill=(210, 235, 255, 70), outline=(255, 255, 255, 145), width=1)
            d.rectangle([xx + 8, xy + 5, xx + xw - 8, xy + xh - 4], outline=(235, 245, 255, 200), width=1)

            if not self.greeter_mode:
                cx, cy, cw, ch = self.close_rect
                d.rounded_rectangle([cx, cy, cx + cw, cy + ch], radius=2, fill=(195, 72, 62, 178), outline=(255, 215, 210, 185), width=1)
                cm_x, cm_y = cx + cw // 2, cy + ch // 2
                d.line([(cm_x - 4, cm_y - 3), (cm_x + 4, cm_y + 3)], fill=(255, 255, 255, 248), width=2)
                d.line([(cm_x - 4, cm_y + 3), (cm_x + 4, cm_y - 3)], fill=(255, 255, 255, 248), width=2)

        return Image.alpha_composite(base, ov)

    def _get_keycap(self, w, h, active=False):
        cache = self._active_key_cache if active else self._normal_key_cache
        key = (w, h)
        if key in cache:
            return cache[key]
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        g = ImageDraw.Draw(img)
        mid = int(h * 0.48)
        for yy in range(h):
            if active:
                if yy < mid:
                    t = yy / max(1, mid)
                    c = int(178 * (1 - t) + 128 * t)
                else:
                    t = (yy - mid) / max(1, h - mid)
                    c = int(115 * (1 - t) + 78 * t)
                col = (c, c + 6, c + 12, 240)
            else:
                if yy < mid:
                    t = yy / max(1, mid)
                    v = int(58 * (1 - t) + 28 * t)
                else:
                    t = (yy - mid) / max(1, h - mid)
                    v = int(16 * (1 - t) + 7 * t)
                col = (v, v + 1, v + 3, 244)
            g.line([(0, yy), (w - 1, yy)], fill=col)
        km = Image.new("L", (w, h), 0)
        ImageDraw.Draw(km).rounded_rectangle([0, 0, w - 1, h - 1], radius=3, fill=255)
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        out.paste(img, (0, 0), km)
        od = ImageDraw.Draw(out)
        od.rounded_rectangle([0, 0, w - 1, h - 1], radius=3, outline=(6, 10, 14, 248), width=1)
        od.rounded_rectangle([1, 1, w - 2, h - 2], radius=2,
                             outline=(255, 255, 255, 105 if active else 50), width=1)
        od.line([(3, 1), (w - 4, 1)], fill=(255, 255, 255, 170 if active else 94), width=1)
        cache[key] = out
        return out

    def render(self, shift_on=False, caps_on=False, ctrl_on=False, alt_on=False, pressed_key=None):
        """Return a rendered RGBA PIL.Image of the Aero Glass OSK."""
        img = self._base_frame.copy()
        d = ImageDraw.Draw(img)
        f_key = _font(14, False)
        f_mod = _font(11, False)
        f_shift = _font(9, False)
        f_num = _font(14, False)

        for k in self.keys:
            x0, y0, w, h = k["x"], k["y"], k["w"], k["h"]
            x1, y1 = x0 + w - 1, y0 + h - 1
            active = (
                k is pressed_key
                or (k["ksym"] == "Shift_L" and shift_on)
                or (k["ksym"] == "Caps_Lock" and caps_on)
                or (k["ksym"] == "Control_L" and ctrl_on)
                or (k["ksym"] == "Alt_L" and alt_on)
            )
            # Soft cyan-white glass halo around each key
            d.rounded_rectangle([x0 - 1, y0 - 1, x1 + 1, y1 + 1], radius=4,
                                outline=(170, 232, 255, 120), width=1)
            cap = self._get_keycap(w, h, active=active)
            img.paste(cap, (x0, y0), cap)

            kind = k["kind"]
            if kind == "win":
                _draw_win_flag(d, x0 + 8, y0 + 8, 12)
            elif kind == "enter":
                d.text((x0 + 7, y0 + 5), "Enter", font=f_mod, fill=(255, 255, 255, 248))
                ax, ay = x1 - 16, y0 + h // 2 + 6
                d.line([(ax + 7, ay - 7), (ax + 7, ay), (ax - 6, ay)], fill=(240, 246, 255, 240), width=2)
                d.polygon([(ax - 9, ay), (ax - 4, ay - 4), (ax - 4, ay + 4)], fill=(240, 246, 255, 240))
            elif kind == "space":
                pass
            elif kind == "dual":
                sym = k["slbl"]
                main = k["lbl"]
                if shift_on:
                    d.text((x0 + 5, y0 + 3), main, font=f_shift, fill=(185, 200, 215, 220))
                    d.text((x0 + w // 2 - 3, y0 + h // 2 - 4), sym, font=f_num, fill=(255, 255, 255, 252))
                else:
                    d.text((x0 + 5, y0 + 3), sym, font=f_shift, fill=(215, 228, 240, 235))
                    d.text((x0 + w // 2 - 3, y0 + h // 2 - 4), main, font=f_num, fill=(255, 255, 255, 252))
            elif kind in ("mod", "options"):
                d.text((x0 + 5, y0 + 5), k["lbl"], font=f_mod, fill=(255, 255, 255, 248))
            elif kind == "arrow":
                arrows = {"Up": "↑", "Down": "↓", "Left": "←", "Right": "→"}
                d.text((x0 + 6, y0 + 5), arrows.get(k["ksym"], k["lbl"]), font=f_mod, fill=(245, 250, 255, 245))
            else:
                use_upper = shift_on ^ caps_on
                ch = k["slbl"] if use_upper else k["lbl"]
                d.text((x0 + 6, y0 + 4), ch, font=f_key, fill=(255, 255, 255, 252))

        return img

    def hit_key(self, px, py):
        for k in self.keys:
            if k["x"] <= px < k["x"] + k["w"] and k["y"] <= py < k["y"] + k["h"]:
                return k
        return None
