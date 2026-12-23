"""Documentary shot library (fast-cut investigative style, see assets/_research/fern-style.md).

An episode's scenes.py can simply do `from docu import *`. Scenes of type "docu" hold a list of
shots; each shot starts at a sentence of that scene's narration ("at": 2 = sentence 2 starts,
2.5 = halfway through it) or at seconds ("t"). Shot types:

    title      big centred line, optional sub, spotlight halo (also used for disclaimers)
    bigtext    huge spaced headline over haze, words in [brackets] get the accent colour
    map        Natural Earth map: camera move, country fills, pins, labels, animated routes
    evidence   source card with serif quote and a highlighter sweep over one phrase
    timeline   glowing line with year nodes; camera follows the active node
    icons      icon array (ice, ship, person, coin) with a counting big number and optional loss
    corkboard  pinned cards with tape, push-pins and red string
    callout    object in a thin circle with a leader-line label (ice block can melt)
    plate      a PNG sequence or still from Blender (shots3d/<name>/), with drift
Every frame then gets the finishing pass in post(): camera drift, grade, vignette and grain.
"""
import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

import align
from canvas import alpha, clamp01, ease_in_out, ease_out, font, mix

KIT = Path(__file__).resolve().parent
BG = (10, 12, 16)
INK = (232, 236, 240)
MUTED = (128, 138, 150)
TEAL = (70, 200, 190)
RED = (214, 72, 64)
AMBER = (236, 160, 70)
HILITE = (190, 64, 52)
PAPER = (232, 224, 208)
ACCENTS = {"teal": TEAL, "red": RED, "amber": AMBER, "ink": INK, "muted": MUTED}

EPISODE_DIR = None        # set by scenes.py so plates can be found


def col(c, default=TEAL):
    if c is None:
        return default
    if isinstance(c, str):
        return ACCENTS.get(c, default)
    return tuple(c)


# ------------------------------------------------------------------------------- timing
def plan(sc, v):
    lead = sc.get("lead", 0.35)
    return lead + v + sc.get("tail", 0.6), lead


def _key_word(sh):
    """The word a shot puts on screen: the [accent] word of a bigtext/title, else its "on" anchor."""
    if sh["type"] in ("bigtext", "title"):
        m = re.search(r"\[([^\]]+)\]", sh.get("text", ""))
        if m:
            return m.group(1)
    return sh.get("on")


def _word_from(sh, sc):
    """Script-word index to start searching from: the first word of sentence int(at)."""
    words = sc.get("_words") or []
    want = int(sh.get("at", 0))
    return next((k for k, w in enumerate(words) if w["sentence"] >= want), 0)


def _shot_start(sh, sc):
    if "t" in sh:
        return float(sh["t"])
    if "after" in sh:                                     # inside a moment: so many seconds after that line was said
        s = (sc.get("_sentences") or [])[sh["after"]]
        return s["end"] + float(sh.get("wait", .3))
    if sh.get("on") and sc.get("_words"):
        k = align.find(sc["_words"], sh["on"], _word_from(sh, sc))
        if k is not None:
            return max(0.0, sc["_words"][k]["start"] - sh.get("lead", sc.get("_word_lead", 0.3)))
        print(f"! {sc['id']}: on-screen word {sh['on']!r} is not in the narration; using at={sh.get('at', 0)}")
    sents = sc.get("_sentences") or []
    at = float(sh.get("at", 0))
    if not sents:
        return at * 3.0
    i = min(int(at), len(sents) - 1)
    f = at - int(at)
    s = sents[i]
    return 0.0 if at == 0 else s["start"] + f * (s["end"] - s["start"])


_SUBS = ("items", "pins", "labels")    # parts of a shot that can carry their own "on" word (they use "delay")


def _word_at(sh_or_part, sc, from_index):
    """Scene time when this anchor's word is spoken, minus the lead (None if not found)."""
    words = sc.get("_words") or []
    if not words or not sh_or_part.get("on"):
        return None
    k = align.find(words, sh_or_part["on"], from_index)
    if k is None:
        return None
    return words[k]["start"] - sh_or_part.get("lead", sc.get("_word_lead", 0.3))


def _resolve(sh, sc, start):
    """Copy of a shot with word cues turned into local times: "_key_t" for the [accent] word of a
    bigtext/title, and "delay" for any item, pin, label or node that has its own "on" word."""
    words = sc.get("_words") or []
    if not words:
        return sh
    out, fr = dict(sh), _word_from(sh, sc)
    key = _key_word(sh)
    if key and sh["type"] in ("bigtext", "title") and "[" in sh.get("text", ""):
        t = _word_at({"on": key, "lead": sh.get("accent_lead", sc.get("_accent_lead", 0.1))}, sc, fr)
        if t is not None:
            out["_key_t"] = max(0.0, t - start)
    if sh.get("punch"):
        # punch-ins: the frame cuts tighter on these words (counts as a cut for pacing)
        pts = []
        for w in sh["punch"]:
            t = _word_at({"on": w, "lead": sh.get("lead", sc.get("_word_lead", 0.3))}, sc, fr)
            if t is not None and t - start > 0.4:
                pts.append(round(t - start, 3))
        out["_punch_t"] = sorted(pts)
    for name in _SUBS:
        if isinstance(sh.get(name), list):
            parts = []
            for p in sh[name]:
                t = _word_at(p, sc, fr) if isinstance(p, dict) else None
                parts.append({**p, "delay": max(0.0, t - start)} if t is not None else p)
            out[name] = parts
    return out


def _starts(sc, shots):
    starts = [_shot_start(sh, sc) for sh in shots]
    starts[0] = 0.0
    for a, b in zip(starts, starts[1:]):
        if b < a:
            print(f"! {sc['id']}: shot starts go backwards ({a:.2f} s then {b:.2f} s); check the 'on'/'at' order")
            break
    return starts


_RESOLVED = {}


def shot_at(sc, t, dur):
    shots = sc.get("shots") or [{"type": "title", "text": sc.get("heading", "")}]
    ck = (sc["id"], id(sc.get("_words")))
    if ck not in _RESOLVED:
        starts = _starts(sc, shots)
        _RESOLVED[ck] = (starts, [_resolve(sh, sc, st) for sh, st in zip(shots, starts)])
    starts, resolved = _RESOLVED[ck]
    i = max(k for k, s in enumerate(starts) if s <= t + 1e-6)
    end = starts[i + 1] if i + 1 < len(starts) else dur
    return resolved[i], t - starts[i], max(0.4, end - starts[i]), i


def moments(sc, dur):
    """The stretches of a scene where the pictures carry the story: [(start, end, kind, seconds of dip first)].
    A script line asks for one with "hold": {"len", "kind", "dip"}; "open" and "close" on the scene do it for its lead and tail."""
    s, out = sc.get("_sentences") or [], []
    if sc.get("open") and s:
        out.append((0.0, s[0]["start"], sc["open"], 0.0))
    for i, ln in enumerate(sc.get("read") or []):
        h = ln.get("hold")
        if h and i < len(s):
            out.append((s[i]["end"], s[i + 1]["start"] if i + 1 < len(s) else dur, h.get("kind", "answer"), h.get("dip", .4)))
    if sc.get("close") and s:
        out.append((s[-1]["end"], dur, sc["close"], 0.0))
    return out


def shot_times(sc, dur, at=0.7):
    """Review times: one point inside every shot (used by render.py --stills)."""
    shots = sc.get("shots") or []
    starts = [0.0] + [_shot_start(sh, sc) for sh in shots[1:]]
    ends = starts[1:] + [dur]
    return [s + (e - s) * at for s, e in zip(starts, ends)]


def shot_list(sc, dur):
    """Every shot's start (scene seconds), type, and the words it puts on screen with the moment each
    appears ("keys": [{"word", "at"}]); "from" is where to start looking for them in the script."""
    shots = sc.get("shots") or []
    if not shots:
        return []
    starts = _starts(sc, shots)
    out = []
    for st, sh in zip(starts, shots):
        r = _resolve(sh, sc, st)
        keys = []
        key = _key_word(sh)
        if key:
            keys.append({"word": key, "at": round(st + r.get("_key_t", 0.0), 3)})
        for name in _SUBS:
            for p in r.get(name) or []:
                if isinstance(p, dict) and p.get("on"):
                    keys.append({"word": p["on"], "at": round(st + p.get("delay", 0.0), 3)})
        out.append({"start": round(st, 3), "type": sh["type"], "keys": keys, "from": _word_from(sh, sc),
                    "punches": [round(st + p, 3) for p in r.get("_punch_t", [])],
                    **({"max_wait": sh["max_wait"]} if "max_wait" in sh else {})})
    return out


def sfx(sc, dur):
    """Sound effects for a scene. Every cut gets a soft swish; titles hit with a boom on their accent word;
    paper, pins, map pings and shutters follow what appears on screen, at the moment it appears.
    A shot's "sfx" overrides its cut sound ("" for none); "sfx_extra": [[seconds, kind], ...] adds more."""
    out = []
    shots = sc.get("shots") or []
    starts = _starts(sc, shots) if shots else []
    for k, (sh, t0) in enumerate(zip(shots, starts)):
        r = _resolve(sh, sc, t0)
        kind = sh.get("sfx")
        if kind is None:
            kind = "boom" if sh["type"] in ("title", "bigtext") and sh.get("hit", True) else "swish"
        if kind == "boom":
            at = t0 + r.get("_key_t", 0.0)          # the hit lands with the accent word
            out.append((max(0.0, at - 0.05), "boom"))
        elif kind and k > 0:
            out.append((max(0.0, t0 - 0.18), kind))
        typ = sh["type"]
        if typ == "icons" and sh.get("tick", False):
            out += [(t0 + 0.2 + i * 0.08, "tick") for i in range(6)]
        if typ == "evidence":
            out.append((t0 + 0.05, "paper"))
        if typ == "corkboard":
            for i, it in enumerate(r.get("items") or []):
                out.append((t0 + it.get("delay", 0.15 + 0.3 * i) + 0.05, "pin"))
        if typ == "map":
            for i, p in enumerate(r.get("pins") or []):
                out.append((t0 + p.get("delay", 0.2 + 0.25 * i), "ping"))
        if typ == "photo" and sh.get("style") == "print":
            out.append((t0 + 0.05, "paper"))
        if typ == "callout":
            out.append((t0 + 0.1, "stamp"))
        for p in r.get("_punch_t", []):
            out.append((max(0.0, t0 + p - 0.12), "swish"))
        for at, kd in sh.get("sfx_extra", []):
            out.append((t0 + float(at), kd))
    return out


def music_cues(sc, dur):
    """Music shaping for render.py: a shot with "drop": true makes the music fall away just before it and
    come back on it (with an impact); "lift": true swells into it."""
    out = []
    shots = sc.get("shots") or []
    for sh, t0 in zip(shots, _starts(sc, shots) if shots else []):
        at = t0 + _resolve(sh, sc, t0).get("_key_t", 0.0)
        if sh.get("drop"):
            out.append((at, "drop"))
        if sh.get("lift"):
            out.append((at, "lift"))
    return out


# ------------------------------------------------------------------------------- frame
def background(sc, cv):
    pass


def frame(sc, t, dur, cv):
    sh, lt, sd, _ = shot_at(sc, t, dur)
    SHOTS[sh["type"]](sh, lt, sd, cv)
    if sh.get("label"):
        cv.text((cv.w - 36, 30), sh["label"] if isinstance(sh["label"], str) else "Abstract visualization",
                15, alpha(INK, 0.75), "regular", anchor="ra")


# ------------------------------------------------------------------------------- finishing
@lru_cache(maxsize=4)
def _vignette(w, h, strength):
    y, x = np.ogrid[-1:1:h * 1j, -1:1:w * 1j]
    r = np.sqrt((x * 0.85) ** 2 + y ** 2)
    return (1 - strength * np.clip(r - 0.35, 0, None) ** 1.6).astype(np.float32)[..., None]


@lru_cache(maxsize=4)
def _grain(w, h, n=8):
    rng = np.random.default_rng(11)
    g = rng.standard_normal((n, h, w)).astype(np.float32)
    return g


def post(sc, t, dur, img):
    sh, lt, sd, idx = shot_at(sc, t, dur)
    w, h = img.size
    # camera drift: slow push and lateral slide, alternating direction per shot
    z = sh.get("drift", 0.0 if sh["type"] in ("photo", "footage", "plate") else
               0.05 if sh["type"] not in ("map", "timeline") else 0.04)
    punches = [p for p in sh.get("_punch_t", []) if p <= lt]
    if z or punches:
        f = ease_in_out(lt / sd) if sh.get("ease") else lt / sd
        s = (1 + z * f) * (sh.get("punch_zoom", 1.22) ** len(punches))
        dx = (1 if idx % 2 else -1) * z * 0.35 * w * (f - 0.5)
        cx, cy = w / 2 + dx, h / 2
        a, e = 1 / s, 1 / s
        c, fcoef = cx - a * w / 2, cy - e * h / 2
        img = img.transform((w, h), Image.AFFINE, (a, 0, c, 0, e, fcoef), resample=Image.BICUBIC)
    g = sc.get("grade", {})
    arr = np.asarray(img).astype(np.float32) / 255
    # split toning: cool shadows, warm highlights; gentle desaturation and contrast
    lum = arr @ np.array([0.299, 0.587, 0.114], np.float32)
    sat = g.get("saturation", 0.82)
    arr = lum[..., None] + (arr - lum[..., None]) * sat
    sh_t = np.array(g.get("shadows", [0.00, 0.025, 0.035]), np.float32)
    hi_t = np.array(g.get("highlights", [0.03, 0.01, -0.02]), np.float32)
    wgt = lum[..., None]
    arr = arr + sh_t * (1 - wgt) ** 2 + hi_t * wgt ** 2
    con = g.get("contrast", 1.06)
    arr = (arr - 0.5) * con + 0.5
    arr *= _vignette(w, h, g.get("vignette", 0.55))
    grain = _grain(w, h)[int(t * 30) % 8]
    arr += grain[..., None] * g.get("grain", 0.018)
    return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))


# ------------------------------------------------------------------------------- helpers
def haze(cv, seed, t, n=40, color=(200, 210, 220), drift=8):
    rng = np.random.default_rng(seed)
    xs, ys = rng.random(n) * cv.w, rng.random(n) * cv.h
    rs, sp = 1 + rng.random(n) * 2.5, 0.4 + rng.random(n)
    for x, y, r, v in zip(xs, ys, rs, sp):
        yy = (y - t * drift * v) % cv.h
        xx = (x + math.sin(t * 0.5 + y) * 6) % cv.w
        cv.circle((xx, yy), r, fill=alpha(color, 0.10 + 0.08 * v))


@lru_cache(maxsize=8)
def _spot_sprite(W, Hh, cx, cy, w):
    """Soft light cone below a halo ring, blurred once and cached (no banding)."""
    from PIL import ImageDraw
    img = Image.new("L", (W, Hh), 0)
    d = ImageDraw.Draw(img)
    d.polygon([(cx - w * 0.45, cy), (cx + w * 0.45, cy), (cx + w * 1.3, Hh), (cx - w * 1.3, Hh)], fill=46)
    d.ellipse([cx - w * 0.6, cy - w * 0.12, cx + w * 0.6, cy + w * 0.12], fill=90)
    img = img.filter(ImageFilter.GaussianBlur(w * 0.35))
    fade = Image.linear_gradient("L").resize((W, Hh))          # brighter near the ring
    from PIL import ImageChops
    img = ImageChops.multiply(img, ImageChops.invert(fade).point(lambda v: 90 + v * 0.65))
    return img


def spotlight(cv, cx, cy, w, color=(255, 255, 255), a=1.0):
    k = cv.k
    mask = _spot_sprite(cv.img.width, cv.img.height, int(cx * k), int(cy * k), int(w * k))
    if a < 1:
        mask = mask.point(lambda v: int(v * a))
    layer = Image.new("RGB", cv.img.size, color[:3])
    cv.img.paste(layer, (0, 0), mask)
    cv.d.ellipse([(cx - w / 2) * k, (cy - 22) * k, (cx + w / 2) * k, (cy + 22) * k],
                 outline=alpha(color, a), width=int(12 * k))


def slide_text(cv, xy, s, size, color, kind, anchor, lt, delay=0.0, dist=60, dur=0.35):
    """Text that slides in with a motion-blur trail."""
    f = ease_out((lt - delay) / dur)
    if f <= 0:
        return
    x, y = xy
    off = (1 - f) * dist
    if f < 1:
        for k in range(4, 0, -1):
            cv.text((x - off - k * 10 * (1 - f), y), s, size, alpha(color, 0.12 * f), kind, anchor)
    cv.text((x - off, y), s, size, alpha(color, f), kind, anchor)


def wrap(cv, text, size, kind, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if cur and cv.text_size(cand, size, kind)[0] > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def dark_bg(cv, top=(18, 21, 26), bottom=(8, 9, 12)):
    n = 24
    for i in range(n):
        c = mix(top, bottom, i / (n - 1))
        cv.rect((0, cv.h * i / n, cv.w, cv.h * (i + 1) / n + 2), fill=c)


def grid_marks(cv, color=(255, 255, 255), a=0.08, step=160):
    for x in range(step // 2, int(cv.w), step):
        for y in range(step // 2, int(cv.h), step):
            cv.line([(x - 6, y), (x + 6, y)], alpha(color, a), 1.5, caps=False)
            cv.line([(x, y - 6), (x, y + 6)], alpha(color, a), 1.5, caps=False)


# ------------------------------------------------------------------------------- title / bigtext
def s_title(sh, lt, sd, cv):
    dark_bg(cv, (12, 13, 16), (4, 4, 6))
    a = ease_out(lt / 0.6)
    if sh.get("halo", True):
        spotlight(cv, cv.w / 2, cv.h * 0.18, 300, a=a)
    haze(cv, 3, lt, 30)
    y = cv.h * 0.52
    lines = sh.get("text", "").split("\n")
    size = sh.get("size", 26 if sh.get("small") else 64)
    kind = "regular" if sh.get("small") else "bold"
    for i, line in enumerate(lines):
        cv.text((cv.w / 2, y + i * size * 1.35), line, size, alpha(INK, a), kind, anchor="mm")
    if sh.get("sub"):
        b = ease_out((lt - 0.5) / 0.6)
        cv.text((cv.w / 2, y + len(lines) * size * 1.35 + 20), sh["sub"], 26, alpha(MUTED, b), "regular", anchor="mm")


def _rich(cv, x, y, text, size, kind, a, accent, anchor_center=True, track=0.0, a_hot=None):
    """Draw text where [words] use the accent colour; supports extra letter tracking."""
    parts, cur, hot = [], "", False
    for ch in text:
        if ch in "[]":
            if cur:
                parts.append((cur, hot))
            cur, hot = "", ch == "["
        else:
            cur += ch
    if cur:
        parts.append((cur, hot))
    def width(s):
        return sum(cv.text_size(c, size, kind)[0] + track for c in s) if track else cv.text_size(s, size, kind)[0]
    total = sum(width(p) for p, _ in parts)
    xx = x - total / 2 if anchor_center else x
    for p, hot in parts:
        c = alpha(accent if hot else INK, a if (a_hot is None or not hot) else a_hot)
        if track:
            for ch in p:
                cv.text((xx, y), ch, size, c, kind, anchor="lm")
                xx += cv.text_size(ch, size, kind)[0] + track
        else:
            cv.text((xx, y), p, size, c, kind, anchor="lm")
            xx += width(p)


def s_bigtext(sh, lt, sd, cv):
    dark_bg(cv, (20, 24, 30), (6, 7, 9))
    haze(cv, 5, lt, 60)
    a = ease_out(lt / 0.4)
    track = 22 * (1 - ease_out(lt / 1.2)) + sh.get("track", 6)
    size = sh.get("size", 150)
    plain = sh["text"].replace("[", "").replace("]", "")
    widest = cv.text_size(plain, size, "black")[0] + (22 + sh.get("track", 6)) * len(plain)
    if widest > cv.w * 0.9:                    # shrink long lines to fit (same size for the whole shot)
        f = cv.w * 0.9 / widest
        size, track = size * f, track * f
    kt = sh.get("_key_t")          # the [accent] word lands when the voice says it
    a_hot = None if kt is None else ease_out((lt - kt) / 0.18)
    _rich(cv, cv.w / 2, cv.h * 0.47, sh["text"], size, "black", a, col(sh.get("color"), RED), track=track,
          a_hot=a_hot)
    if sh.get("sub"):
        b = ease_out((lt - 0.35) / 0.5)
        cv.text((cv.w / 2, cv.h * 0.47 + size * 0.75), sh["sub"], 30, alpha(MUTED, b), "semibold", anchor="mm")


# ------------------------------------------------------------------------------- maps
@lru_cache(maxsize=1)
def _world():
    d = json.loads((KIT / "data" / "ne_110m_admin_0_countries.geojson").read_text(encoding="utf-8"))
    out = []
    for f in d["features"]:
        p = f["properties"]
        iso = p.get("ADM0_A3") or p.get("ISO_A3")
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        rings = []
        for poly in polys:
            for ring in poly[:1]:                       # outer rings are enough at this scale
                a = np.array(ring, np.float64)
                rings.append(np.column_stack([a[:, 0], _merc(a[:, 1])]))
        out.append((iso, p.get("NAME", ""), rings))
    return out


def _merc(lat):
    lat = np.clip(np.asarray(lat, np.float64), -82, 82)
    return np.degrees(np.log(np.tan(np.radians(45 + lat / 2))))


class MapView:
    def __init__(self, cv, lon, lat, span):
        self.cv, self.s = cv, cv.w / span
        self.cx, self.cy = lon, float(_merc(lat))

    def xy(self, lon, lat):
        return (self.cv.w / 2 + (lon - self.cx) * self.s, self.cv.h / 2 - (float(_merc(lat)) - self.cy) * self.s)

    def arr(self, ring):
        x = self.cv.w / 2 + (ring[:, 0] - self.cx) * self.s
        y = self.cv.h / 2 - (ring[:, 1] - self.cy) * self.s
        return x, y


MAP_STYLES = {
    "dark": dict(ocean=(12, 15, 20), land=(34, 39, 46), border=(58, 64, 74), label=INK, grid=0.07),
    "paper": dict(ocean=(226, 216, 196), land=(206, 186, 150), border=(170, 150, 116), label=(60, 44, 30), grid=0.0),
}


def _route_pts(view, pts, n=60):
    out = []
    for (a, b), (c, d) in zip(pts, pts[1:]):
        for i in range(n):
            f = i / n
            out.append(view.xy(a + (c - a) * f, b + (d - b) * f))
    out.append(view.xy(*pts[-1]))
    return out


def s_map(sh, lt, sd, cv):
    st = MAP_STYLES[sh.get("style", "dark")]
    cv.fill(st["ocean"])
    f = ease_in_out(lt / min(sd, sh.get("move", sd)))
    v0 = sh.get("view", [0, 20, 360])
    v1 = sh.get("to", v0)
    lon, lat, span = (v0[i] + (v1[i] - v0[i]) * f for i in range(3))
    view = MapView(cv, lon, lat, span)
    fills = {k: col(v) for k, v in (sh.get("fills") or {}).items()}
    fa = ease_out(lt / 0.6)
    for iso, name, rings in _world():
        fill = mix(st["land"], fills[iso], sh.get("fill_strength", 0.6) * fa) if iso in fills else st["land"]
        for ring in rings:
            x, y = view.arr(ring)
            if x.max() < -50 or x.min() > cv.w + 50 or y.max() < -50 or y.min() > cv.h + 50:
                continue
            pts = list(zip(x.tolist(), y.tolist()))
            cv.polygon(pts, fill)
            cv.line(pts + [pts[0]], st["border"], 1.4, caps=False)
    if st["grid"]:
        grid_marks(cv, a=st["grid"])
    for lat_line in sh.get("parallels", []):          # e.g. [{"lat": 0, "text": "Equator"}]
        _, y = view.xy(0, lat_line["lat"])
        a = ease_out((lt - 0.3) / 0.5)
        cv.dashed((0, y), (cv.w, y), alpha(INK, 0.35 * a), 2, dash=10, gap=10)
        cv.text((40, y - 22), lat_line.get("text", "").upper(), 20, alpha(INK, 0.6 * a), "din", anchor="lm")
    # routes
    for r in sh.get("routes", []):
        p0, p1 = r.get("anim", [0.1, 0.9])
        prog = clamp01((lt / sd - p0) / max(0.01, p1 - p0))
        pts = _route_pts(view, r["points"])
        n = max(2, int(len(pts) * ease_in_out(prog)))
        c = col(r.get("color"), INK)
        for i in range(0, n - 1, 6):
            cv.line(pts[i:min(i + 4, n)], c, 3.2, caps=False)
        if 0 < prog:
            head = pts[n - 1]
            cv.glow(head, 7, c, strength=0.5)
            cv.circle(head, 6, fill=c)
    # pins
    for i, p in enumerate(sh.get("pins", [])):
        a = ease_out((lt - p.get("delay", 0.2 + 0.25 * i)) / 0.4)
        if a <= 0:
            continue
        xy = view.xy(p["lon"], p["lat"])
        c = col(p.get("color"), RED)
        pulse = (lt * 0.8 + i * 0.3) % 1
        cv.circle(xy, 10 + 34 * pulse, outline=alpha(c, a * (1 - pulse)), width=2.5)
        cv.glow(xy, 9, c, strength=0.6 * a)
        cv.circle(xy, 8, fill=alpha(c, a))
        if p.get("reticle"):
            r = 40 + 30 * (1 - a)
            cv.circle(xy, r, outline=alpha(INK, a), width=2)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cv.line([(xy[0] + dx * (r - 12), xy[1] + dy * (r - 12)), (xy[0] + dx * (r + 12), xy[1] + dy * (r + 12))],
                        alpha(INK, a), 2, caps=False)
        if p.get("label"):
            _map_label(cv, (xy[0] + p.get("dx", 22), xy[1] + p.get("dy", -26)), p["label"], a, p.get("box", True), st)
    for i, lb in enumerate(sh.get("labels", [])):
        a = ease_out((lt - lb.get("delay", 0.4 + 0.15 * i)) / 0.5)
        if a > 0:
            _map_label(cv, view.xy(lb["lon"], lb["lat"]), lb["text"], a, lb.get("box", False), st, lb.get("size", 30))


def _map_label(cv, xy, text, a, box, st, size=24):
    text = text.upper()
    if box:
        w, h = cv.text_size(text, size, "din")
        x, y = xy
        cv.rect((x - 8, y - h / 2 - 8, x + w + 10, y + h / 2 + 8), fill=alpha((238, 240, 242), a), radius=3)
        cv.text((x + 1, y), text, size, alpha((20, 22, 26), a), "din", anchor="lm")
    else:
        _rich_spaced(cv, xy, text, size, alpha(st["label"], a))


def _rich_spaced(cv, xy, text, size, color, track=5):
    total = sum(cv.text_size(c, size, "semibold")[0] + track for c in text) - track
    x = xy[0] - total / 2
    for c in text:
        cv.text((x, xy[1]), c, size, color, "semibold", anchor="lm")
        x += cv.text_size(c, size, "semibold")[0] + track


# ------------------------------------------------------------------------------- evidence
def s_evidence(sh, lt, sd, cv):
    dark_bg(cv, (24, 27, 31), (12, 13, 15))
    grid_marks(cv, a=0.05)
    w = sh.get("width", 1100)
    x0 = (cv.w - w) / 2
    a = ease_out(lt / 0.4)
    slide_text(cv, (cv.w / 2, cv.h * 0.26), sh.get("source", "").upper(), 30, INK, "serifbold", "mm", lt, dist=0)
    if sh.get("date"):
        cv.text((cv.w / 2, cv.h * 0.26 + 40), sh["date"], 20, alpha(MUTED, a), "regular", anchor="mm")
    size = sh.get("size", 52)
    lines = wrap(cv, sh["quote"], size, "serif", w)
    y0 = cv.h * 0.42
    lh = size * 1.32
    phrase = sh.get("highlight", "")
    hp = ease_in_out((lt - sh.get("hl_at", 0.6)) / 0.55)
    for i, line in enumerate(lines):
        y = y0 + i * lh
        if phrase and hp > 0:
            _highlight(cv, line, phrase, x0, y, size, hp)
        slide_text(cv, (x0, y), line, size, INK, "serif", "lm", lt, delay=0.08 * i, dist=40)
    if sh.get("note"):
        cv.text((cv.w / 2, y0 + len(lines) * lh + 40), sh["note"], 20, alpha(MUTED, a), "regular", anchor="mm")


def _highlight(cv, line, phrase, x0, y, size, p):
    low, ph = line.lower(), phrase.lower()
    i = low.find(ph)
    spans = []
    if i >= 0:
        spans.append((i, i + len(ph)))
    else:   # phrase broken across lines: highlight any of its words on this line
        for word in ph.split():
            j = low.find(word)
            if j >= 0:
                spans.append((j, j + len(word)))
    for s, e in spans:
        xs = x0 + cv.text_size(line[:s], size, "serif")[0] if s else x0
        we = cv.text_size(line[s:e], size, "serif")[0]
        cv.rect((xs - 6, y - size * 0.55, xs - 6 + (we + 12) * p, y + size * 0.55), fill=alpha(HILITE, 0.9))


# ------------------------------------------------------------------------------- timeline
def s_timeline(sh, lt, sd, cv):
    dark_bg(cv, (14, 18, 30), (6, 8, 14))
    grid_marks(cv, a=0.05)
    nodes = sh["nodes"]
    active = sh.get("active", len(nodes) - 1)
    gap = sh.get("gap", 520)
    f = ease_in_out(lt / min(sd, 1.6))
    start_i = sh.get("from", max(0, active - 1))
    cam = (start_i + (active - start_i) * f) * gap
    y = cv.h * 0.5
    c = col(sh.get("color"), (90, 230, 150))
    x_first = cv.w / 2 - cam
    x_last = x_first + (len(nodes) - 1) * gap
    cv.line([(x_first - 400, y), (x_last + 400, y)], alpha(c, 0.25), 3, caps=False)
    cv.line([(x_first - 400, y), (cv.w / 2, y)], c, 4, caps=False)
    for i, nd in enumerate(nodes):
        x = x_first + i * gap
        on = i <= start_i + (active - start_i) * f + 0.01
        hot = i == active and f > 0.9
        r = 26 if hot else 18
        if hot:
            cv.glow((x, y), r, c, strength=0.5)
        cv.circle((x, y), r, fill=c if on else (40, 46, 60))
        cv.text((x, y - 70), nd["year"], 44 if hot else 32, INK if on else MUTED, "bold", anchor="mm")
        lines = nd.get("label", "").split("\n")
        for k, ln in enumerate(lines):
            cv.text((x, y + 66 + k * 34), ln, 28 if hot else 24, INK if hot else MUTED, "semibold", anchor="mm")


# ------------------------------------------------------------------------------- icons
def icon(cv, kind, xy, s, color):
    x, y = xy
    if kind == "ice":
        top = [(x, y - s * 0.55), (x + s * 0.5, y - s * 0.3), (x, y - s * 0.05), (x - s * 0.5, y - s * 0.3)]
        left = [(x - s * 0.5, y - s * 0.3), (x, y - s * 0.05), (x, y + s * 0.5), (x - s * 0.5, y + s * 0.25)]
        right = [(x + s * 0.5, y - s * 0.3), (x, y - s * 0.05), (x, y + s * 0.5), (x + s * 0.5, y + s * 0.25)]
        cv.polygon(top, mix(color, (255, 255, 255), 0.45))
        cv.polygon(left, color)
        cv.polygon(right, mix(color, (0, 0, 0), 0.25))
    elif kind == "ship":
        cv.polygon([(x - s * 0.55, y + s * 0.1), (x + s * 0.55, y + s * 0.1), (x + s * 0.38, y + s * 0.4), (x - s * 0.4, y + s * 0.4)], color)
        cv.line([(x, y + s * 0.1), (x, y - s * 0.55)], color, max(1.5, s * 0.06), caps=False)
        cv.polygon([(x + s * 0.04, y - s * 0.5), (x + s * 0.42, y - s * 0.02), (x + s * 0.04, y - s * 0.02)], color)
    elif kind == "person":
        cv.circle((x, y - s * 0.32), s * 0.18, fill=color)
        cv.rect((x - s * 0.26, y - s * 0.1, x + s * 0.26, y + s * 0.45), fill=color, radius=s * 0.18)
    else:  # coin
        cv.circle((x, y), s * 0.4, fill=color)
        cv.circle((x, y), s * 0.28, outline=mix(color, (0, 0, 0), 0.3), width=max(1, s * 0.05))


def s_icons(sh, lt, sd, cv):
    dark_bg(cv, (22, 25, 30), (8, 9, 11))
    n, kind = sh["count"], sh.get("icon", "ice")
    cols = sh.get("cols", 20)
    rows = math.ceil(n / cols)
    s = min(46, 1000 / cols, 520 / max(1, rows))
    gx, gy = s * 1.25, s * 1.15
    x0 = cv.w / 2 - (cols - 1) * gx / 2
    y0 = cv.h * 0.44 - (rows - 1) * gy / 2
    c = col(sh.get("color"), (170, 215, 235))
    lose_from = sh.get("lose_from")
    lose_p = ease_in_out((lt - sh.get("lose_at", 1.4)) / 1.0) if lose_from is not None else 0
    shown = int(n * ease_out(lt / sh.get("fill", 0.9)))
    for i in range(shown):
        r, k = divmod(i, cols)
        cc = c
        if lose_from is not None and i >= lose_from:
            cc = mix(c, RED, lose_p)
            if lose_p > 0.6:
                cc = alpha(cc, 1 - (lose_p - 0.6) / 0.4 * 0.8)
        icon(cv, kind, (x0 + k * gx, y0 + r * gy), s, cc)
    num = sh.get("number")
    if num:
        val = num
        if sh.get("count_to") is not None:
            val = f"{int(sh['count_to'] * ease_out(lt / 1.0)):,}" + sh.get("unit", "")
        if lose_from is not None and lose_p > 0.5 and sh.get("after"):
            val = sh["after"]
        cv.text((cv.w / 2, y0 + rows * gy + 60), val, 64, INK, "bold", anchor="mm")
    if sh.get("caption"):
        cv.text((cv.w / 2, y0 + rows * gy + 118), sh["caption"], 26, MUTED, "semibold", anchor="mm")


# ------------------------------------------------------------------------------- corkboard
@lru_cache(maxsize=2)
def _cork(w, h, k):
    rng = np.random.default_rng(5)
    small = rng.normal(0, 1, (h // 6 + 1, w // 6 + 1))
    base = np.array([58, 42, 30], np.float32)
    tex = base + small[..., None] * 9
    img = Image.fromarray(np.clip(tex, 0, 255).astype(np.uint8)).resize((round(w * k), round(h * k)), Image.BICUBIC)
    return img.filter(ImageFilter.GaussianBlur(1.2 * k))


def s_corkboard(sh, lt, sd, cv):
    cv.img.paste(_cork(int(cv.w), int(cv.h), cv.k), (0, 0))
    cv.rect((0, 0, cv.w, cv.h), fill=(0, 0, 0, 90))
    items = sh["items"]
    pins = {}
    for i, it in enumerate(items):
        a = ease_out((lt - it.get("delay", 0.15 + 0.3 * i)) / 0.35)
        if a <= 0:
            continue
        x, y = it["xy"]
        w, h = it.get("size", (300, 200))
        card = cv.sub(w + 20, h + 20)
        paper = it.get("paper", PAPER)
        card.rect((10, 10, w + 10, h + 10), fill=(paper[0], paper[1], paper[2], int(255 * a)), radius=3)
        if it.get("silhouette"):
            card.circle((w / 2 + 10, h * 0.28 + 10), h * 0.14, fill=alpha((50, 50, 54), a))
            card.rect((w / 2 + 10 - h * 0.24, h * 0.45 + 10, w / 2 + 10 + h * 0.24, h * 0.70 + 10), fill=alpha((50, 50, 54), a), radius=h * 0.12)
            card.text((w / 2 + 10, h * 0.28 + 10), "?", h * 0.16, alpha(paper, a), "black", anchor="mm")
        lines = it.get("text", "").split("\n")
        ty = h * (0.84 if it.get("silhouette") else 0.5) + 10 - (len(lines) - 1) * 17
        for k, ln in enumerate(lines):
            card.text((w / 2 + 10, ty + k * 34), ln, it.get("font", 28) if k == 0 else 22,
                      alpha((30, 28, 26), a), "bold" if k == 0 else "semibold", anchor="mm")
        cv.paste_rgba(card.img, (x, y), it.get("rot", 0))
        if it.get("tape"):
            tw, _ = cv.text_size(it["tape"], 22, "din")
            cv.rect((x - tw / 2 - 12, y - h / 2 - 34, x + tw / 2 + 12, y - h / 2 + 2), fill=alpha((236, 232, 220), a))
            cv.text((x, y - h / 2 - 16), it["tape"], 22, alpha((20, 20, 20), a), "din", anchor="mm")
        pin = (x, y - h / 2 + 18)
        pins[it.get("id", i)] = pin
        cv.circle((pin[0] + 3, pin[1] + 4), 10, fill=(0, 0, 0, int(90 * a)))
        cv.circle(pin, 10, fill=alpha(RED, a))
        cv.circle((pin[0] - 3, pin[1] - 3), 3.5, fill=(255, 255, 255, int(150 * a)))
    for j, (p, q) in enumerate(sh.get("strings", [])):
        if p in pins and q in pins:
            f = ease_in_out((lt - 0.6 - 0.3 * j) / 0.6)
            if f > 0:
                a0, b0 = pins[p], pins[q]
                cv.line([a0, (a0[0] + (b0[0] - a0[0]) * f, a0[1] + (b0[1] - a0[1]) * f)], (200, 40, 36), 3.5)


# ------------------------------------------------------------------------------- callout
def ice_block(cv, xy, s, melt=0.0, color=(185, 225, 240)):
    x, y = xy
    h = s * (1 - 0.55 * melt)
    top_y = y + s * 0.5 - h
    cv.polygon([(x - s * 0.62, top_y + s * 0.22), (x, top_y - s * 0.08), (x + s * 0.62, top_y + s * 0.22), (x, top_y + s * 0.52)],
               mix(color, (255, 255, 255), 0.5))
    cv.polygon([(x - s * 0.62, top_y + s * 0.22), (x, top_y + s * 0.52), (x, y + s * 0.82), (x - s * 0.62, y + s * 0.52)], color)
    cv.polygon([(x + s * 0.62, top_y + s * 0.22), (x, top_y + s * 0.52), (x, y + s * 0.82), (x + s * 0.62, y + s * 0.52)],
               mix(color, (40, 60, 80), 0.3))
    cv.line([(x - s * 0.4, top_y + s * 0.3), (x - s * 0.15, top_y + s * 0.42)], (255, 255, 255, 140), 3)
    if melt > 0:
        cv.d.ellipse([(x - s * (0.7 + melt)) * cv.k, (y + s * 0.78) * cv.k, (x + s * (0.7 + melt)) * cv.k, (y + s * 0.98) * cv.k],
                     fill=alpha((150, 200, 230), 0.35 * melt))


def s_callout(sh, lt, sd, cv):
    bgc = sh.get("bg", "dark")
    if bgc == "paper":
        cv.fill(PAPER)
        ink = (50, 40, 30)
    else:
        dark_bg(cv)
        ink = INK
    cx, cy, r = cv.w * 0.42, cv.h * 0.52, 230
    a = ease_out(lt / 0.5)
    cv.circle((cx, cy), r, outline=alpha(AMBER, a), width=2.5)
    melt = ease_in_out((lt - 0.5) / max(0.5, sd - 0.8)) * sh.get("melt", 0)
    ice_block(cv, (cx, cy - 30), 150, melt)
    p = ease_out((lt - 0.4) / 0.5)
    ex, ey = cx + r * 0.71, cy - r * 0.71
    lx, ly = ex + 120 * p, ey - 90 * p
    cv.line([(ex, ey), (lx, ly)], alpha(ink, p), 2, caps=False)
    if p > 0.9:
        cv.text((lx + 14, ly - 18), sh.get("value", ""), 54, ink, "bold", anchor="lm")
        if sh.get("caption"):
            cv.text((lx + 16, ly + 30), sh["caption"], 26, alpha(ink, 0.7), "semibold", anchor="lm")
    if sh.get("title"):
        cv.text((cx, cy + r + 50), sh["title"], 34, alpha(ink, a), "bold", anchor="mm")


# ------------------------------------------------------------------------------- plates (Blender)
@lru_cache(maxsize=8)
def _plate_frames(name):
    d = Path(EPISODE_DIR or ".") / "shots3d" / name
    return sorted(d.glob("*.png")) if d.exists() else []


@lru_cache(maxsize=8)            # each entry is a full supersampled frame (~22 MB at 1920x960 x2)
def _load(path, size):
    return Image.open(path).convert("RGB").resize(size, Image.BICUBIC)


def s_plate(sh, lt, sd, cv):
    frames = _plate_frames(sh["name"])
    if not frames:
        dark_bg(cv)
        cv.text((cv.w / 2, cv.h / 2), f"[3D plate '{sh['name']}' not rendered]", 28, MUTED, "regular", anchor="mm")
        return
    fps = sh.get("fps", 30)
    i = min(len(frames) - 1, int(lt * fps * sh.get("speed", 1.0)))
    size = (round(cv.w * cv.k), round(cv.h * cv.k))
    cv.img.paste(_load(str(frames[i]), size), (0, 0))
    if sh.get("caption"):
        a = ease_out((lt - 0.3) / 0.4)
        cv.text((cv.w / 2, cv.h - 70), sh["caption"], 30, alpha(INK, a), "semibold", anchor="mm")


# ------------------------------------------------------------------------------- photos and footage
# Media files live in <episode>/media/ and must have an entry in media/sources.json (written by
# assets/_kit/source.py). Anything without a cleared entry is stamped "NOT CLEARED" on screen, so an
# unlicensed picture cannot slip into a finished video unnoticed.
@lru_cache(maxsize=1)
def _sources():
    p = Path(EPISODE_DIR or ".") / "media" / "sources.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def media_entry(name):
    return _sources().get(name)


def _cleared(entry):
    if not entry:
        return False
    if entry.get("basis") == "fair_use":
        return bool(entry.get("approved_by")) and bool(entry.get("purpose"))
    return entry.get("basis") in ("public_domain", "cc0", "cc_by", "cc_by_sa", "licensed", "own")


def _stamp(cv, name, entry):
    if _cleared(entry):
        return
    why = "no entry in media/sources.json" if not entry else (
        "fair use not approved" if entry.get("basis") == "fair_use" else f"basis '{entry.get('basis')}'")
    cv.rect((cv.w / 2 - 330, 24, cv.w / 2 + 330, 92), fill=(170, 30, 30))
    cv.text((cv.w / 2, 46), "NOT CLEARED", 30, INK, "black", anchor="mm")
    cv.text((cv.w / 2, 76), f"{name}: {why}", 16, INK, "regular", anchor="mm")


def _credit(cv, sh, entry, a=1.0):
    text = sh.get("credit") or (entry or {}).get("credit")
    if text:
        cv.text((36, cv.h - 30), text, 15, alpha(INK, 0.7 * a), "regular", anchor="ls")


@lru_cache(maxsize=16)
def _media_image(name, crop=None):
    """A media picture, optionally cropped to (x0, y0, x1, y1) as 0-1 fractions (scan borders, one half
    of a stereo card)."""
    img = Image.open(Path(EPISODE_DIR or ".") / "media" / name).convert("RGB")
    if crop:
        x0, y0, x1, y1 = crop
        img = img.crop((round(x0 * img.width), round(y0 * img.height), round(x1 * img.width), round(y1 * img.height)))
    return img


def _cover(img, w, h):
    """Scale to cover w x h (no letterbox)."""
    s = max(w / img.width, h / img.height)
    return img.resize((max(w, round(img.width * s)), max(h, round(img.height * s))), Image.LANCZOS)


@lru_cache(maxsize=8)
def _photo_base(name, w, h, over, crop=None):
    """The photo scaled to cover the frame with `over` extra margin for camera moves."""
    return _cover(_media_image(name, crop), round(w * over), round(h * over))


def _kb(img, w, h, cx, cy, zoom):
    """Crop a w x h view centred at (cx, cy) (0-1 of the image) at `zoom` (1 = image covers the frame)."""
    vw, vh = img.width / zoom, img.height / zoom
    vw, vh = min(vw, img.width), min(vh, img.height)
    x0 = min(max(cx * img.width - vw / 2, 0), img.width - vw)
    y0 = min(max(cy * img.height - vh / 2, 0), img.height - vh)
    return img.transform((w, h), Image.EXTENT, (x0, y0, x0 + vw, y0 + vh), resample=Image.BICUBIC)


def s_photo(sh, lt, sd, cv):
    """A still photo with a camera move. Fields:
    file            name in <episode>/media/
    move            {"from": [cx, cy, zoom], "to": [cx, cy, zoom]}  (default: slow push to the centre)
    focus           [x0, y0, x1, y1] (0-1): a subject region that moves a little faster than the rest,
                    for a 2.5D parallax feel
    style           "full" (default) or "print": a mounted print on a dark table, slightly rotated
    crop            [x0, y0, x1, y1] (0-1) part of the picture to use
    caption, credit text on screen (credit defaults to the sources.json entry)"""
    entry = media_entry(sh["file"])
    W, Hh = round(cv.w * cv.k), round(cv.h * cv.k)
    f = ease_in_out(min(1.0, lt / max(sd, 0.1)))
    mv = sh.get("move") or {"from": [0.5, 0.5, 1.0], "to": [0.5, 0.48, 1.12]}
    cx, cy, z = [a + (b - a) * f for a, b in zip(mv["from"], mv["to"])]
    if sh.get("style") == "print":
        dark_bg(cv, (26, 24, 22), (10, 9, 8))
        pw = round(W * sh.get("print_w", 0.62))
        img = _media_image(sh["file"], tuple(sh["crop"]) if sh.get("crop") else None)
        ph = round(pw * img.height / img.width)
        ph = min(ph, round(Hh * 0.8))
        pw = round(ph * img.width / img.height)
        pic = _kb(_cover(img, pw, ph), pw, ph, cx, cy, max(1.0, z))
        border = round(pw * 0.025)
        card = Image.new("RGBA", (pw + 2 * border, ph + 2 * border), (236, 230, 216, 255))
        card.paste(pic, (border, border))
        shadow = Image.new("RGBA", card.size, (0, 0, 0, 150)).filter(ImageFilter.GaussianBlur(1))
        ang = sh.get("rot", -2.0) * (1 - 0.3 * f)
        s = 0.96 + 0.06 * f
        card = card.resize((round(card.width * s), round(card.height * s)), Image.BICUBIC)
        shadow = shadow.resize(card.size)
        for im, off in ((shadow.filter(ImageFilter.GaussianBlur(round(18 * cv.k))), 22 * cv.k), (card, 0)):
            r = im.rotate(ang, resample=Image.BICUBIC, expand=True)
            cv.img.paste(r, (round(W / 2 - r.width / 2 + off), round(Hh / 2 - r.height / 2 + off)), r)
    else:
        over = 1.0
        base = _photo_base(sh["file"], W, Hh, over, tuple(sh["crop"]) if sh.get("crop") else None)
        frame_img = _kb(base, W, Hh, cx, cy, z)
        if sh.get("focus"):
            # subject layer: same crop, zoomed slightly more, feathered in over the background
            x0, y0, x1, y1 = sh["focus"]
            fz = z * (1 + 0.05 * f)
            fg = _kb(base, W, Hh, cx, cy, fz)
            mask = Image.new("L", (W, Hh), 0)
            from PIL import ImageDraw
            ImageDraw.Draw(mask).rectangle([x0 * W, y0 * Hh, x1 * W, y1 * Hh], fill=255)
            mask = mask.filter(ImageFilter.GaussianBlur(round(0.04 * W)))
            frame_img = Image.composite(fg, frame_img, mask)
        cv.img.paste(frame_img, (0, 0))
    if sh.get("caption"):
        a = ease_out((lt - 0.3) / 0.4)
        cv.text((cv.w / 2, cv.h - 70), sh["caption"], 30, alpha(INK, a), "semibold", anchor="mm")
    _credit(cv, sh, entry)
    _stamp(cv, sh["file"], entry)


def _footage_frames(name, start, dur, w, h, fps):
    """Decode a stretch of a clip once into a cache folder of JPEGs at frame size."""
    import shutil
    import subprocess
    cache = Path(EPISODE_DIR or ".") / "out" / "_cache" / "footage" / f"{Path(name).stem}-{start:.2f}-{dur:.2f}-{w}x{h}-{fps}"
    done = cache / "done"
    if not done.exists():
        cache.mkdir(parents=True, exist_ok=True)
        src = Path(EPISODE_DIR or ".") / "media" / name
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t",
                        f"{dur:.3f}", "-i", str(src), "-an", "-vf",
                        f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
                        "-q:v", "3", str(cache / "%05d.jpg")], check=True)
        done.write_text("ok")
    return sorted(cache.glob("*.jpg"))


def s_footage(sh, lt, sd, cv):
    """A video clip. Fields: file (in <episode>/media/), in (start seconds), speed (1.0), length (seconds
    to decode; default 12), caption, credit. Sound from the clip is not used; the mix stays the kit's."""
    entry = media_entry(sh["file"])
    W, Hh = round(cv.w * cv.k), round(cv.h * cv.k)
    fps = 30
    frames = _footage_frames(sh["file"], float(sh.get("in", 0)), float(sh.get("length", 12)), W, Hh, fps)
    if not frames:
        dark_bg(cv)
        cv.text((cv.w / 2, cv.h / 2), f"[footage '{sh['file']}' missing]", 28, MUTED, "regular", anchor="mm")
        return
    i = min(len(frames) - 1, int(lt * fps * sh.get("speed", 1.0)))
    cv.img.paste(_load(str(frames[i]), (W, Hh)), (0, 0))
    if sh.get("caption"):
        a = ease_out((lt - 0.3) / 0.4)
        cv.text((cv.w / 2, cv.h - 70), sh["caption"], 30, alpha(INK, a), "semibold", anchor="mm")
    _credit(cv, sh, entry)
    _stamp(cv, sh["file"], entry)


def media_used(ep):
    """(file, entry) for every photo/footage file an episode uses, for credits in the description."""
    seen = {}
    for sc in ep.get("scenes", []):
        for sh in sc.get("shots") or []:
            name = sh.get("file") or sh.get("src")             # "src" in 3D films (film.py)
            if sh.get("type") in ("photo", "footage") and name not in seen:
                seen[name] = media_entry(name)
    return list(seen.items())


SHOTS = {"title": s_title, "bigtext": s_bigtext, "map": s_map, "evidence": s_evidence, "timeline": s_timeline,
         "icons": s_icons, "corkboard": s_corkboard, "callout": s_callout, "plate": s_plate,
         "photo": s_photo, "footage": s_footage}
