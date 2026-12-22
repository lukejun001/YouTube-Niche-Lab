"""Antique-style chart textures for the table-top maps (coastlines: Natural Earth, public domain).

    python assets/micro-history/charts.py      -> media/chart1.png (Boston to Martinique), chart2.png (Boston to Calcutta)

The json next to each picture holds the route in chart units (0..1) for stage.py and the animated line.
Routes are illustrative: sailing ships followed the winds.
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "_kit"))
import docu                                                              # noqa: E402

W, H = 3600, 1800
FONT = next(f for f in ("C:/Windows/Fonts/BOD_I.TTF", "C:/Windows/Fonts/georgiai.ttf", "C:/Windows/Fonts/timesi.ttf") if os.path.exists(f))
CHARTS = {
    1: dict(lon=(-104, -20), mid=27, ship=.74, heading=200,
            route=[(-71.0, 42.3), (-69, 40), (-65.5, 34), (-62, 27), (-60, 20), (-61.1, 14.6)],
            text=[("ATLANTIC OCEAN", -45, 33, 84), ("Caribbean Sea", -74.5, 15.0, 52), ("NORTH AMERICA", -93, 39, 64), ("SOUTH AMERICA", -64, 5.2, 52)]),
    2: dict(lon=(-98, 112), mid=3, ship=.80, heading=60,
            route=[(-71, 42.3), (-55, 38), (-38, 26), (-27, 8), (-29, -8), (-24, -26), (0, -37), (20, -39), (45, -35), (68, -22), (82, -4),
                   (87.5, 10), (88.3, 21.8)],
            text=[("ATLANTIC", -48, 16, 74), ("OCEAN", -45, 9, 74), ("INDIAN OCEAN", 76, -29, 74), ("AFRICA", 20, 8, 96), ("SOUTH AMERICA", -58, -12, 60),
                  ("INDIA", 78.5, 21, 50)]),
}


def spline(p, n=26):
    p = [p[0]] + list(p) + [p[-1]]
    out = []
    for i in range(1, len(p) - 2):
        a, b, c, d = (np.array(q, float) for q in p[i - 1:i + 3])
        for k in range(n):
            t = k / n
            out.append(tuple(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)))
    return out + [tuple(p[-1])]


def chart(k):
    c = CHARTS[k]
    l0, l1 = c["lon"]
    s = W / (l1 - l0)
    my = float(docu._merc(c["mid"]))
    X, Y = (lambda lo: (lo - l0) * s), (lambda la: H / 2 - (float(docu._merc(la)) - my) * s)
    r = np.random.RandomState(k)
    n = sum(np.asarray(Image.fromarray((r.rand(4 * 2 ** o, 8 * 2 ** o) * 255).astype(np.uint8)).resize((W, H), 3), np.float32) / 255 / 2 ** o for o in range(6)) / 2
    land = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(land)
    rings = []
    for _, _, rs in docu._world():
        for q in rs:
            pts = [((x - l0) * s, H / 2 - (y - my) * s) for x, y in q]
            if max(p[0] for p in pts) > -50 and min(p[0] for p in pts) < W + 50:
                rings.append(pts)
                d.polygon(pts, fill=255)
                d.line(pts + [pts[0]], fill=255, width=3)                    # close hairline gaps between countries
    m = np.asarray(land, np.float32) / 255
    near = np.asarray(land.filter(ImageFilter.GaussianBlur(26)), np.float32) / 255
    sea, soil = np.array([176, 158, 116], np.float32), np.array([206, 180, 124], np.float32)
    img = sea * (1 - m[..., None]) + soil * m[..., None]
    img *= (1 - .42 * near * (1 - m))[..., None]                                # engraved coast shading
    img *= (.72 + .5 * n)[..., None]
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im, "RGBA")
    ink = (52, 34, 20)
    step = 5 if k == 1 else 10
    for lo in range(-180, 181, step):
        d.line([(X(lo), 0), (X(lo), H)], fill=(*ink, 60), width=2)
    for la in range(-60, 71, step):
        d.line([(0, Y(la)), (W, Y(la))], fill=(*ink, 60), width=2)
    for la, name in ((0, "EQUATOR"), (23.4, "TROPIC OF CANCER")):
        d.line([(0, Y(la)), (W, Y(la))], fill=(120, 30, 16, 170), width=5)
        d.text((60, Y(la) - 14), name, font=ImageFont.truetype(FONT, 40), fill=(120, 30, 16, 210), anchor="ls")
    for x0, y0 in ((X(-42 if k == 1 else -14), Y(22 if k == 1 else -20)),):              # rhumb lines
        for i in range(32):
            a = i * math.tau / 32
            d.line([(x0, y0), (x0 + 5000 * math.cos(a), y0 + 5000 * math.sin(a))], fill=(*ink, 34 if i % 4 else 70), width=2)
    edge = land.filter(ImageFilter.MaxFilter(5))                             # coastline only: no modern borders in 1806
    edge = Image.fromarray(((np.asarray(edge) > 128) & (np.asarray(land.filter(ImageFilter.MinFilter(5))) < 128)).astype(np.uint8) * 235)
    im.paste(ink, (0, 0), edge)
    for t, lo, la, size in c["text"]:
        f = ImageFont.truetype(FONT, size)
        x = X(lo) - sum(f.getlength(ch) + size * .28 for ch in t) / 2
        for ch in t:
            d.text((x, Y(la)), ch, font=f, fill=(*ink, 220), anchor="lm")
            x += f.getlength(ch) + size * .28
    for a, w in ((26, 10), (46, 3), (78, 5)):
        d.rectangle([a, a, W - a, H - a], outline=(*ink, 230), width=w)
    im.save(os.path.join(HERE, "media", f"chart{k}.png"))
    rt = [(X(a) / W, 1 - Y(b) / H) for a, b in spline(c["route"])]
    i = int(c["ship"] * (len(rt) - 1))
    json.dump(dict(route=rt, ship=rt[i], ship_at=c["ship"], heading=c["heading"], ends=[rt[0], rt[-1]]),
              open(os.path.join(HERE, "media", f"chart{k}.json"), "w"))
    im.resize((900, 450)).save(os.path.join(sys.argv[1], f"chart{k}.png")) if len(sys.argv) > 1 else None


if __name__ == "__main__":
    for k in CHARTS:
        chart(k)
