"""Small anti-aliased drawing layer on top of Pillow.

Everything is drawn at `ss`x resolution and box-filtered down in finish(),
which gives smooth lines and text without extra dependencies.
Coordinates are always given in output pixels (e.g. 1920x1080).
"""
import math
import os

from PIL import Image, ImageDraw, ImageFont

_FONT_DIRS = [
    os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"),
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/TTF",
    "/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
]
_FONT_FILES = {
    "black": ["seguibl.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "bold": ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"],
    "semibold": ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "regular": ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "Arial.ttf"],
    "mono": ["consolab.ttf", "consola.ttf", "DejaVuSansMono-Bold.ttf", "Menlo.ttc"],
    "serif": ["georgia.ttf", "times.ttf", "DejaVuSerif.ttf"],
    "serifbold": ["georgiab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf"],
    "din": ["bahnschrift.ttf", "segoeui.ttf", "DejaVuSans.ttf"],
    "light": ["segoeuil.ttf", "segoeui.ttf", "DejaVuSans.ttf"],
}
_font_cache = {}


def font(kind, px):
    key = (kind, int(px))
    if key in _font_cache:
        return _font_cache[key]
    f = None
    for name in _FONT_FILES.get(kind, _FONT_FILES["regular"]):
        for d in _FONT_DIRS:
            p = os.path.join(d, name)
            if os.path.exists(p):
                f = ImageFont.truetype(p, int(px))
                break
        if f:
            break
    if f is None:
        f = ImageFont.load_default(int(px))
    _font_cache[key] = f
    return f


def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp01(x)
    return 3 * x * x - 2 * x * x * x


def mix(c1, c2, t):
    t = clamp01(t)
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))


def alpha(c, a):
    """Colour with alpha 0..1."""
    return (c[0], c[1], c[2], int(255 * clamp01(a)))


class Canvas:
    def __init__(self, w=1920, h=1080, ss=2, base=None, color=(0, 0, 0), scale=1.0):
        # w, h are logical units; the image is w*scale*ss pixels wide.
        self.w, self.h, self.ss = w, h, ss
        self.k = ss * scale
        if base is not None:
            self.img = base.copy()
        else:
            self.img = Image.new("RGB", (round(w * self.k), round(h * self.k)), color)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    # -- primitives ---------------------------------------------------------
    def _p(self, pts):
        s = self.k
        return [(x * s, y * s) for x, y in pts]

    def fill(self, color):
        self.d.rectangle([0, 0, self.img.width, self.img.height], fill=color)

    def line(self, pts, color, width=4, caps=True):
        """Polyline stroked as one filled polygon: smooth edges, no alpha overlap."""
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        if len(pts) < 2:
            return
        opaque = len(color) == 3 or color[3] == 255
        if len(pts) <= 4:
            for a, b in zip(pts, pts[1:]):
                self.d.polygon(self._stroke([a, b], width), fill=color)
            if opaque:
                for p in pts[1:-1]:
                    self.circle(p, width / 2, fill=color)
        else:
            self.d.polygon(self._stroke(pts, width), fill=color)
        if caps and opaque:
            for p in (pts[0], pts[-1]):
                self.circle(p, width / 2, fill=color)

    def _stroke(self, pts, width):
        k, hw, n = self.k, width / 2, len(pts)
        left, right = [], []
        for i in range(n):
            x0, y0 = pts[max(i - 1, 0)]
            x1, y1 = pts[min(i + 1, n - 1)]
            d = math.hypot(x1 - x0, y1 - y0) or 1.0
            nx, ny = -(y1 - y0) / d, (x1 - x0) / d
            x, y = pts[i]
            left.append(((x + nx * hw) * k, (y + ny * hw) * k))
            right.append(((x - nx * hw) * k, (y - ny * hw) * k))
        return left + right[::-1]

    def dashed(self, p0, p1, color, width=3, dash=14, gap=10):
        x0, y0 = p0
        x1, y1 = p1
        L = math.hypot(x1 - x0, y1 - y0)
        if L == 0:
            return
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        s = 0.0
        while s < L:
            e = min(L, s + dash)
            self.line([(x0 + ux * s, y0 + uy * s), (x0 + ux * e, y0 + uy * e)], color, width, caps=False)
            s += dash + gap

    def circle(self, c, r, fill=None, outline=None, width=0):
        s = self.k
        x, y = c
        self.d.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s],
                       fill=fill, outline=outline, width=int(width * s))

    def rect(self, box, fill=None, radius=0, outline=None, width=0):
        s = self.k
        x0, y0, x1, y1 = box
        self.d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s], radius=radius * s,
                                 fill=fill, outline=outline, width=int(width * s))

    def polygon(self, pts, fill):
        self.d.polygon(self._p(pts), fill=fill)

    def arrow(self, p0, p1, color, width=6, head=20):
        x0, y0 = p0
        x1, y1 = p1
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 2:
            return
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        head = min(head, L * 0.6)
        bx, by = x1 - ux * head, y1 - uy * head
        self.line([(x0, y0), (bx, by)], color, width)
        nx, ny = -uy, ux
        self.polygon([(x1, y1), (bx + nx * head * 0.55, by + ny * head * 0.55),
                      (bx - nx * head * 0.55, by - ny * head * 0.55)], color)

    def text(self, xy, s, size, color, kind="bold", anchor="la", spacing=0.2):
        x, y = xy
        f = font(kind, size * self.k)
        self.d.text((x * self.k, y * self.k), s, font=f, fill=color, anchor=anchor,
                    spacing=int(size * spacing * self.k), align="center" if anchor[0] == "m" else "left")

    def text_size(self, s, size, kind="bold"):
        f = font(kind, size * self.k)
        b = self.d.textbbox((0, 0), s, font=f)
        return (b[2] - b[0]) / self.k, (b[3] - b[1]) / self.k

    def glow(self, c, r, color, strength=0.35, rings=6, spread=2.4):
        for i in range(rings, 0, -1):
            rr = r * (1 + (spread - 1) * i / rings)
            self.circle(c, rr, fill=alpha(color, strength * (1 - i / (rings + 1)) ** 2))

    def paste_rgba(self, sprite, center, angle=0.0):
        """Alpha-composite an RGBA sprite (already at canvas pixel scale k) centred at center."""
        if angle:
            sprite = sprite.rotate(angle, resample=Image.BICUBIC, expand=True)
        x = int(center[0] * self.k - sprite.width / 2)
        y = int(center[1] * self.k - sprite.height / 2)
        self.img.paste(sprite, (x, y), sprite)

    def sub(self, w, h):
        """A transparent sub-canvas (logical w x h) sharing this canvas' scale, for rotated cards."""
        c = Canvas.__new__(Canvas)
        c.w, c.h, c.ss, c.k = w, h, self.ss, self.k
        c.img = Image.new("RGBA", (round(w * self.k), round(h * self.k)), (0, 0, 0, 0))
        c.d = ImageDraw.Draw(c.img, "RGBA")
        return c

    # -- output -------------------------------------------------------------
    def finish(self):
        if self.ss == 1:
            return self.img
        return self.img.reduce(self.ss)
