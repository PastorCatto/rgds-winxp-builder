"""Crate's look: the olive, flat-bevelled style of a 2004 game client.

The widgets are rgds_handheld's Canvas, drawn differently, so the Handheld
Console and the Tuner keep their XP look.
"""
import os

import rgds_handheld as hw
from rgds_handheld import pygame

BG, DARK, DEEP = (76, 88, 68), (62, 70, 55), (46, 52, 40)
LIGHT, SHADE = (136, 145, 128), (40, 46, 34)
TEXT, DIM, WHITE = (216, 222, 211), (160, 170, 149), (255, 255, 255)
GOLD, SELECT, GREEN = (196, 181, 80), (149, 136, 49), (120, 200, 90)
XP_BLUE, XP_RED = (0, 84, 227), (214, 74, 44)

# Wine's Tahoma, the face of that time
FONT_DIRS = ("~/win4wine/.local/wine-install/share/wine/fonts",
             "~/win4wine/.local/shared/drive_c/windows/Fonts",
             "~/win4wine/.local/prefix/drive_c/windows/Fonts",
             "/usr/share/wine/fonts")


def tahoma(bold):
    name = "tahomabd.ttf" if bold else "tahoma.ttf"
    for folder in FONT_DIRS:
        path = os.path.join(os.path.expanduser(folder), name)
        if os.path.isfile(path):
            return path
    return None


class Canvas(hw.Canvas):
    smooth = False                  # no anti-aliasing, as it was then

    def start(self, colour=BG):
        super().start(colour)

    def font(self, size, bold=False):
        if (size, bold) not in self.fonts:
            path = tahoma(bold)
            self.fonts[size, bold] = (pygame.font.Font(path, size) if path
                                      else super().font(size - 1, bold))
        return self.fonts[size, bold]

    def text(self, x, y, string, colour=TEXT, size=13, bold=False, anchor="midleft", width=None):
        font = self.font(size, bold)
        if width and font.size(string)[0] > width:
            while string and font.size(string + "…")[0] > width:
                string = string[:-1]
            string += "…"
        image = font.render(string, self.smooth, colour)
        rect = image.get_rect(**{anchor: (x, y)})
        self.surface.blit(image, rect)
        return rect

    def wrap(self, string, width, size=13, bold=False, lines=2):
        """The text broken between words, to at most so many lines."""
        font, out = self.font(size, bold), [""]
        for word in string.split():
            longer = f"{out[-1]} {word}".strip()
            if out[-1] and font.size(longer)[0] > width and len(out) < lines:
                out.append(word)
            else:
                out[-1] = longer
        return out

    def bevel(self, box, fill=BG, inset=False):
        box = pygame.Rect(box)
        top, bottom = (SHADE, LIGHT) if inset else (LIGHT, SHADE)
        right, low = box.right - 1, box.bottom - 1
        self.surface.fill(fill, box)
        pygame.draw.line(self.surface, top, box.topleft, (right, box.y))
        pygame.draw.line(self.surface, top, box.topleft, (box.x, low))
        pygame.draw.line(self.surface, bottom, (box.x, low), (right, low))
        pygame.draw.line(self.surface, bottom, (right, box.y), (right, low))

    def button(self, box, label, action, value=None, fill=None, colour=TEXT, size=13, bold=False):
        box = pygame.Rect(box)
        chosen = fill == SELECT
        self.bevel(box, SELECT if chosen else BG, inset=chosen)
        self.text(box.centerx, box.centery, label, WHITE if chosen else colour, size,
                  bold or chosen, "center", box.w - 6)
        self.hit(box, action, value)

    def xp_frame(self, box, title, action):
        """An XP window frame, for the pop-up Crate draws inside its own window."""
        box = pygame.Rect(box)
        pygame.draw.rect(self.surface, XP_BLUE, box, border_top_left_radius=8,
                         border_top_right_radius=8)
        for row in range(2, 28):                            # the caption's sheen
            shade = (0, 84 + max(0, 12 - row) * 5, 227 + max(0, 12 - row) * 2)
            pygame.draw.line(self.surface, shade, (box.x + 3, box.y + row), (box.right - 4, box.y + row))
        self.text(box.x + 10, box.y + 15, title, WHITE, 13, True, width=box.w - 56)
        close = pygame.Rect(box.right - 30, box.y + 4, 24, 21)
        pygame.draw.rect(self.surface, XP_RED, close, border_radius=3)
        pygame.draw.rect(self.surface, WHITE, close, 1, border_radius=3)
        inner = close.inflate(-14, -11)
        pygame.draw.line(self.surface, WHITE, inner.topleft, inner.bottomright, 2)
        pygame.draw.line(self.surface, WHITE, inner.topright, inner.bottomleft, 2)
        self.hit(close.inflate(10, 8), action)              # larger for a finger
        self.surface.fill(BG, (box.x + 3, box.y + 28, box.w - 6, box.h - 31))

    def title_bar(self, label):
        """The heading of the bottom screen's panel, which is not a window."""
        pygame.draw.rect(self.surface, GOLD, (9, 7, 14, 14), 1)       # a crate
        pygame.draw.line(self.surface, GOLD, (9, 7), (22, 20))
        pygame.draw.line(self.surface, GOLD, (22, 7), (9, 20))
        self.text(30, 14, label, WHITE, 13, True, width=self.surface.get_width() - 40)

    def tabs(self, y, names, current, width=113):
        """Tabs standing on the page that the caller has already drawn at y + 26."""
        for index, name in enumerate(names):
            on = index == current
            box = pygame.Rect(8 + index * width, y if on else y + 4, width - 1, 27 if on else 22)
            self.bevel(box)
            if on:                                      # the tab runs into its page
                pygame.draw.line(self.surface, BG, (box.x + 1, box.bottom - 1),
                                 (box.right - 2, box.bottom - 1))
            self.text(box.centerx, y + 13, name, WHITE if on else DIM, 13, on, "center")
            self.hit(box, "tab", index)

    def header(self, x, y, cells):
        for label, width in cells:
            self.bevel((x, y, width, 22))
            self.text(x + 7, y + 11, label, size=12)
            x += width

    def graph(self, box, label, value, history):
        box = pygame.Rect(box)
        self.bevel(box, DEEP, inset=True)
        for x in range(box.x + 24, box.right - 1, 24):
            pygame.draw.line(self.surface, DARK, (x, box.y + 22), (x, box.bottom - 2))
        for y in range(box.y + 32, box.bottom - 1, 18):
            pygame.draw.line(self.surface, DARK, (box.x + 1, y), (box.right - 2, y))
        if len(history) > 1:
            step = (box.w - 3) / (len(history) - 1)
            points = [(box.x + 1 + i * step, box.bottom - 2 - p * (box.h - 24))
                      for i, p in enumerate(history)]
            pygame.draw.lines(self.surface, GOLD, False, points, 2)
        self.text(box.x + 8, box.y + 12, label, size=12, bold=True)
        self.text(box.right - 8, box.y + 12, value, GOLD, 12, True, "midright")

    def slider(self, x, y, width, label, fraction, action):
        self.text(x, y, label)
        left, right = x + 120, x + width - 52
        self.bevel((left, y - 4, right - left, 8), DEEP, inset=True)
        knob = left + int((right - left) * max(0, min(1, fraction)))
        self.bevel((knob - 7, y - 14, 14, 28))
        self.text(x + width, y, f"{round(fraction * 100)}%", DIM, 12, anchor="midright")
        self.sliders.append((pygame.Rect(left - 12, y - 17, right - left + 24, 34),
                             action, left, right))

    def radio(self, x, y, label, on, action, value=None):
        pygame.draw.circle(self.surface, DEEP, (x + 8, y), 8)
        pygame.draw.circle(self.surface, LIGHT, (x + 8, y), 8, 1)
        if on:
            pygame.draw.circle(self.surface, GOLD, (x + 8, y), 4)
        rect = self.text(x + 24, y, label)
        self.hit((x, y - 13, rect.right - x + 8, 27), action, value)
