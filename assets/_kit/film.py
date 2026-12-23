"""Shots from the 3D sets as finished film frames: camera move, air, type pinned into the scene, grade.

A scene's shots in episode.json (timing works as in docu.py: "on" a word, or "at" a sentence):
    {"type": "set", "shot": "dock_wide", "on": "ship",
     "move": [0, 1],                         part of the rendered camera move to use
     "labels": [{"p": [x, y, z], "text": "...", "sub": "...", "on": "word"}],   pinned to a point in the set
     "items":  [{"kind": "head"|"quote"|"number"|"date", "text": "... [accent] ...", "on": "word", ...}],
     "route":  {"chart": 1, "span": [0, .7]}}                                    a line drawn along a chart
Looks per set (fog, snow, dust, bloom, grade) come from LOOKS in the episode's scenes.py.
"""
import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import docu
from docu import music_cues, plan, sfx, shot_at, shot_list, shot_times       # noqa: F401  (timing and sound cues)
from warp import Shot

LOOKS, SHOT_DIR = {}, None
ICE, INK, WARM = (150, 214, 255), (244, 240, 232), (255, 190, 120)
F = {"head": ("BOD_B.TTF", "georgiab.ttf", "timesbd.ttf"), "ital": ("BOD_I.TTF", "georgiai.ttf", "timesi.ttf"),
     "num": ("BOD_BLAR.TTF", "BOD_B.TTF", "georgiab.ttf"), "caps": ("bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf")}


@lru_cache(maxsize=64)
def font(kind, size):
    for n in F[kind]:
        for d in ("C:/Windows/Fonts/", "/Library/Fonts/", "/System/Library/Fonts/Supplemental/", ""):
            try:
                return ImageFont.truetype(d + n, int(size))
            except OSError:
                pass
    return ImageFont.load_default(int(size))


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


@lru_cache(maxsize=1)
def _cameras():
    """The SHOTS table of the episode's sets.py, read without starting Blender."""
    s = (Path(docu.EPISODE_DIR) / "sets.py").read_text(encoding="utf-8")
    g = {}
    exec(s[s.index("CH = dict"):s.index("\nEXPOSURE")], g)
    return g["SHOTS"]


def _dof(name):
    c = _cameras().get(name) or {}
    if not c.get("fstop"):
        return None
    n = c.get("keys", 4)
    ends = c["look"] if isinstance(c["look"][0], (tuple, list)) else (c["look"], c["look"])
    out = []
    for k in range(n):
        u = k / (n - 1)
        pos = [a + (b - a) * u for a, b in zip(*c["cam"])]
        tgt = c.get("focus") or [a + (b - a) * u for a, b in zip(*ends)]
        out.append(math.dist(pos, tgt))
    return c["fstop"], out


@lru_cache(maxsize=3)
def _shot(name, size):
    return Shot(str(Path(SHOT_DIR) / name), size, LOOKS.get(name) or LOOKS.get(name.split("_")[0]) or {}, _dof(name))


@lru_cache(maxsize=2)
def _still(path, size):
    im = Image.open(path).convert("RGB")
    k = max(size[0] / im.width, size[1] / im.height) * 1.16
    return np.asarray(im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)).astype(np.float32) / 255


# ------------------------------------------------------------------ type
class Type:
    """Text layer with a soft shadow, so words stay readable on any picture without boxes behind them."""

    def __init__(self, size):
        self.k = size[0] / 1920
        self.im = Image.new("RGBA", size, (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)
        self.used = False

    def width(self, s, kind, size, track=0):
        f = font(kind, size * self.k)
        return sum(f.getlength(c) for c in s) / self.k + track * max(0, len(s) - 1) if track else f.getlength(s) / self.k

    def text(self, x, y, s, kind, size, color, a, track=0, anchor="l"):
        """x, y in 1920-wide units; y is the baseline."""
        if a <= 0 or not s:
            return
        self.used = True
        f, k = font(kind, size * self.k), self.k
        w = self.width(s, kind, size, track)
        x -= {"l": 0, "m": w / 2, "r": w}[anchor]
        c = (*color, int(255 * min(1, a)))
        if track:
            for ch in s:
                self.d.text((x * k, y * k), ch, font=f, fill=c, anchor="ls")
                x += f.getlength(ch) / k + track
        else:
            self.d.text((x * k, y * k), s, font=f, fill=c, anchor="ls")

    def line(self, pts, color, a, w=2):
        if a > 0:
            self.used = True
            self.d.line([(x * self.k, y * self.k) for x, y in pts], fill=(*color, int(255 * min(1, a))), width=max(1, round(w * self.k)))

    def dot(self, x, y, r, color, a):
        self.used = True
        k = self.k
        self.d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], fill=(*color, int(255 * min(1, a))))

    def over(self, img):
        if not self.used:
            return img
        rgba = np.asarray(self.im).astype(np.float32) / 255
        a = rgba[..., 3]
        sh = cv2.GaussianBlur(a, (0, 0), 16 * self.k) * .75 + cv2.GaussianBlur(a, (0, 0), 3 * self.k) * .45
        img = img * (1 - np.clip(sh, 0, .72))[..., None]
        return img * (1 - a[..., None]) + rgba[..., :3] * a[..., None]


def _parts(s):
    return [(p.strip("[]"), p.startswith("[")) for p in re.split(r"(\[[^\]]*\])", s) if p]


def _rich(T, x, y, s, kind, size, a, a_hot, color=INK, hot=ICE, anchor="l", track=0):
    ps = _parts(s)
    w = sum(T.width(p, kind, size, track) + (track if track else 0) for p, _ in ps)
    x -= {"l": 0, "m": w / 2, "r": w}[anchor]
    for p, h in ps:
        T.text(x, y, p, kind, size, hot if h else color, a_hot if h else a, track)
        x += T.width(p, kind, size, track) + (track if track else 0)


def _item(T, it, lt, sd):
    d = it.get("delay", .15)
    a = ease((lt - d) / .35) * ease((sd - lt) / .12 if it.get("out") else 1)
    if a <= 0:
        return
    kind, y = it.get("kind", "head"), it.get("y", 820)
    x, anchor = it.get("x", 110), it.get("anchor", "l")
    rise = (1 - ease((lt - d) / .6)) * 22
    if kind == "head":
        size = it.get("size", 104)
        for i, line in enumerate(it["text"].split("\n")):
            _rich(T, x, y + rise + i * size * 1.04, line, "head", size, a, a, anchor=anchor)
    elif kind == "quote":                                   # words arrive with the voice
        size = it.get("size", 70)
        lines, n = it["text"].split("\n"), 0
        total = len(it["text"].split())
        dur = it.get("dur", sd * .6)
        for i, line in enumerate(lines):
            xx = x - (T.width(line.replace("[", "").replace("]", ""), "ital", size) / 2 if anchor == "m" else 0)
            for w in line.split(" "):
                aw = ease((lt - d - dur * n / total) / .3)
                h = "[" in w or "]" in w
                w = w.replace("[", "").replace("]", "")
                T.text(xx, y + i * size * 1.22, w, "ital", size, ICE if h else INK, aw)
                xx += T.width(w + " ", "ital", size)
                n += 1
        if it.get("by"):
            b = ease((lt - d - min(dur, sd * .7)) / .5)
            T.text(x, y + len(lines) * size * 1.22 + 8, it["by"].upper(), "caps", 24, INK, .8 * b, 4, anchor)
    elif kind == "number":                                  # a figure that counts to its value
        v0, v1 = it.get("from", 0), it["to"]
        f = ease((lt - d) / it.get("count", .9))
        s = it.get("pre", "") + f"{round(v0 + (v1 - v0) * f):,}" + it.get("post", "")
        size = it.get("size", 210)
        T.text(x, y + rise, s, "num", size, ICE if it.get("ice", True) else INK, a, 0, anchor)
        if it.get("sub"):
            T.text(x + (size * .1 if anchor == "l" else 0), y + 62, it["sub"].upper(), "caps", 30, INK, a * .95, 6, anchor)
    elif kind == "steps":                                   # months going by
        k = min(int((lt - d) / it.get("each", .5)), len(it["steps"]) - 1)
        T.line([(x, y - 62), (x + 60 * a, y - 62)], ICE, a, 3)
        T.text(x, y, it["steps"][k].upper(), "caps", it.get("size", 34), INK, a, 7, anchor)
        if it.get("sub"):
            T.text(x, y + 42, it["sub"], "ital", 34, INK, a * .85, 0, anchor)
    elif kind == "title":                                   # the name of the film, opening up slowly
        size = it.get("size", 150)
        T.text(960, y, it["text"].upper(), "head", size, INK, ease((lt - d) / .9), 18 + 10 * ease((lt - d) / 3), "m")
        if it.get("sub"):
            T.text(960, y + 92, it["sub"], "ital", 44, INK, ease((lt - d - .5) / .7), 0, "m")
    elif kind == "date":
        T.line([(x, y - 62), (x + 60 * a, y - 62)], ICE, a, 3)
        T.text(x, y, it["text"].upper(), "caps", it.get("size", 34), INK, a, 7, anchor)
        if it.get("sub"):
            T.text(x, y + 42, it["sub"], "ital", 34, INK, a * .85, 0, anchor)


def _label(T, lb, xy, lt):
    d = lb.get("delay", .25)
    a = ease((lt - d) / .3)
    if a <= 0 or xy[2] < .1:
        return
    k = T.k
    x, y = xy[0] / k, xy[1] / k
    dx, dy = lb.get("dx", 90), lb.get("dy", -90)
    g = ease((lt - d) / .45)
    T.dot(x, y, 5, ICE, a)
    T.line([(x, y), (x + dx * g, y + dy * g)], INK, a * .85, 2)
    side = 1 if dx >= 0 else -1
    ex = x + dx * g
    T.line([(ex, y + dy * g), (ex + side * 26 * g, y + dy * g)], INK, a * .85, 2)
    b = ease((lt - d - .18) / .3)
    tx = x + dx + side * 38
    T.text(tx, y + dy + 11, lb["text"].upper(), "caps", lb.get("size", 32), INK, b, 5, "l" if side > 0 else "r")
    if lb.get("sub"):
        T.text(tx, y + dy + 48, lb["sub"], "ital", 32, INK, b * .85, 0, "l" if side > 0 else "r")


@lru_cache(maxsize=4)
def _chart(k):
    with open(Path(docu.EPISODE_DIR) / "media" / f"chart{k}.json") as f:
        return json.load(f)


def _route(img, S, r, u, lt, sd, size):
    c = _chart(r["chart"])
    rt = c["route"]
    s0, s1 = r.get("span", [0, c["ship_at"]])
    p0, p1 = r.get("anim", [.08, .85])
    f = min(max((lt / sd - p0) / (p1 - p0), 0), 1)
    f = f * f * (3 - 2 * f)
    hw = 2.0
    n0, n1 = int(s0 * len(rt)), (s0 + (s1 - s0) * f) * (len(rt) - 1)
    if r.get("draw"):                                       # the line is already at the first value and grows to the second
        a, b = r["draw"]
        q = min(max(lt / sd, 0), 1)
        n1 = (a + (b - a) * q * q * (3 - 2 * q)) * (len(rt) - 1)
    pts = [rt[i] for i in range(n0, int(n1) + 1)]
    if int(n1) + 1 < len(rt):
        q = n1 - int(n1)
        pts.append([rt[int(n1)][j] * (1 - q) + rt[int(n1) + 1][j] * q for j in (0, 1)])
    xy = S.project(u, [((x - .5) * 2 * hw, (y - .5) * 2, .022) for x, y in pts])
    lay = np.zeros((size[1], size[0]), np.float32)
    P = np.array([[(x * 16, y * 16) for x, y, _ in xy]], np.int32)
    if len(xy) > 1:
        cv2.polylines(lay, P, False, 1.0, max(2, round(6 * size[0] / 1920)), cv2.LINE_AA, 4)
    cv2.circle(lay, (int(xy[-1][0] * 16), int(xy[-1][1] * 16)), int(10 * 16 * size[0] / 1920), 1.0, -1, cv2.LINE_AA, 4)
    g = cv2.GaussianBlur(lay, (0, 0), 9) * 1.5 + cv2.GaussianBlur(lay, (0, 0), 28) * 1.6
    col = np.array((.45, .80, 1.0), np.float32)
    img = img * (1 - .85 * lay[..., None]) + lay[..., None] * np.array((.86, .97, 1.0), np.float32) * .95
    return img + g[..., None] * col * .55


# ------------------------------------------------------------------ frame
@lru_cache(maxsize=2)
def _vig(w, h):
    y, x = np.ogrid[-1:1:h * 1j, -1:1:w * 1j]
    return (1 - .42 * np.clip(np.sqrt((x * .9) ** 2 + (y * .95) ** 2) - .45, 0, None) ** 1.5).astype(np.float32)[..., None]


@lru_cache(maxsize=2)
def _grain(w, h):
    r = np.random.default_rng(5)
    out = []
    for _ in range(6):
        g = r.standard_normal((h, w)).astype(np.float32)
        g = g * .6 + cv2.GaussianBlur(r.standard_normal((h, w)).astype(np.float32), (0, 0), 1.0) * 1.6
        out.append(g[..., None])
    return out


def happen(img, sh, lt, size):
    """What happens in a shot besides the camera move:
    "light": [[second, gain], ...] a lamp, a door, black; "flash": [seconds] lightning; "shake": [[second, pixels, length]] a hit;
    "roll": [degrees, seconds] a ship under way."""
    if sh.get("shake") or sh.get("roll"):
        dx = dy = ang = 0.0
        for t0, amp, ln in sh.get("shake") or []:
            if 0 <= lt - t0 < ln:
                f = amp * (1 - (lt - t0) / ln) ** 2
                dx, dy = dx + f * math.sin((lt - t0) * 71), dy + f * math.sin((lt - t0) * 93 + 1.3)
        if sh.get("roll"):
            deg, per = sh["roll"]
            ang = deg * math.sin(2 * math.pi * lt / per)
            dy += deg * 5 * math.sin(2 * math.pi * lt / per * .7 + 1)
        w, h = size
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.045)
        M[:, 2] += np.array([dx, dy]) * w / 1920
        img = cv2.warpAffine(img, M, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    f = sum(math.exp(-(lt - t0 - d) * 9) * a for t0 in sh.get("flash") or [] for d, a in ((0, .7), (.13, 1.0)) if lt >= t0 + d)
    if f > .01:
        img = img * (1 + f * np.array([1.0, 1.15, 1.35], np.float32)) + f * np.array([.05, .07, .10], np.float32)
    if sh.get("light"):
        img = img * float(np.interp(lt, *zip(*sh["light"]))) ** 1.3
    return img


def type_layer(sc, sh, t, lt, sd, size, u):
    """Everything written on a frame. A packed film (pack.py) brings the lettering ready drawn: no fonts needed there."""
    T = Type(size)
    if sc.get("_text"):
        at = _packed_text(sc["_text"]).get(str(round((sc["_start"] + t) * 30)))
        if at:
            im = Image.open(os.path.join(sc["_text"], at[0])).convert("RGBA")
            T.im.paste(im if size[0] == 1920 else im.resize((round(im.width * T.k), round(im.height * T.k)), Image.LANCZOS),
                       (round(at[1] * T.k), round(at[2] * T.k)))
            T.used = True
        return T
    if sh.get("labels") and u is not None:
        for lb, xy in zip(sh["labels"], _shot(sh["shot"], size).project(u, [q["p"] for q in sh["labels"]])):
            _label(T, lb, xy, lt)
    for it in sh.get("items") or []:
        _item(T, it, lt, sd)
    if sh.get("note"):
        T.text(1880, 926, sh["note"], "caps", 17, INK, .62, 2, "r")
    return T


@lru_cache(maxsize=1)
def _packed_text(folder):
    with open(os.path.join(folder, "frames.json"), encoding="utf-8") as f:
        return json.load(f)


def move_at(sh, lt, sd):
    """Where the camera is along its move."""
    m0, m1 = sh.get("move", [0, 1])
    f = lt / sd
    f = f + .06 * math.sin(2 * math.pi * f) * -1            # settle in, drift out
    return m0 + (m1 - m0) * min(max(f, 0), 1)


def film_frame(sc, t, dur, size=(1920, 960)):
    sh, lt, sd, idx = shot_at(sc, t, dur)
    w, h = size
    u = None
    if sh["type"] == "photo":                              # a real photograph, slowly pushed in
        im = _still(str(Path(docu.EPISODE_DIR) / "media" / sh["src"]), size)
        f = lt / sd
        z = 1 + .07 * f
        cw, ch = w / z, h / z
        cx = im.shape[1] * (sh.get("cx", .5) + sh.get("pan", .03) * (f - .5))
        cy = im.shape[0] * sh.get("cy", .5)
        cx, cy = min(max(cx, cw / 2), im.shape[1] - cw / 2), min(max(cy, ch / 2), im.shape[0] - ch / 2)
        M = np.array([[cw / w, 0, cx - cw / 2], [0, ch / h, cy - ch / 2]], np.float32)
        img = cv2.warpAffine(im, M, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        g = img @ np.array([.3, .59, .11], np.float32)
        img = g[..., None] * np.array([1.0, .95, .86], np.float32) * .92
    else:
        S = _shot(sh["shot"], size)
        u = move_at(sh, lt, sd)
        img = S.frame(u, t + idx * 7)
        if sh.get("route"):
            img = _route(img, S, sh["route"], u, lt, sd, size)
    g = {**{"sat": 1.06, "contrast": 1.08, "lift": (.004, .010, .018), "warm": (.02, .005, -.02), "gain": 1.0},
         **(LOOKS.get("grade") or {}), **(sh.get("grade") or {})}
    lum = (img @ np.array([.299, .587, .114], np.float32))[..., None]
    img = lum + (img - lum) * g["sat"]
    img = img * g["gain"] + np.array(g["lift"], np.float32) * (1 - lum) ** 3 + np.array(g["warm"], np.float32) * lum ** 2
    img = (img - .42) * g["contrast"] + .42
    img = happen(img * _vig(w, h), sh, lt, size)
    dark = sh.get("dim", 0)
    if dark:
        img = img * (1 - dark * ease(lt / .4))
    T = type_layer(sc, sh, t, lt, sd, size, u)
    img = T.over(img)
    img = img + _grain(w, h)[int(t * 24) % 6] * .011 * (1.2 - np.clip(lum, 0, 1) * .6)
    a = 1.0
    if sc.get("fade_in"):
        a = min(a, t / sc["fade_in"])
    if sc.get("fade_out"):
        a = min(a, (dur - t) / sc["fade_out"])
    if a < 1:
        img = img * max(a, 0) ** 1.4
    return Image.fromarray((np.clip(img, 0, 1) * 255 + .5).astype(np.uint8))
