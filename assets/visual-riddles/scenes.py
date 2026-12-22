"""Visuals for the 'Which path is fastest?' pilot. Coordinates are 1920x1080."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canvas import alpha, clamp01, ease_in_out, ease_out, mix  # noqa: E402  (kit is on sys.path)
from physics import (CYCLOID, FINISH, R_CYC, R_VALLEY, THETA_END, TAUTO_T, TRACKS,  # noqa: E402
                     VALLEY_BEADS, VALLEY_CX, VALLEY_X, VALLEY_Y)

BG = (12, 16, 27)
PANEL = (24, 30, 46)
WHITE = (238, 242, 250)
MUTED = (140, 152, 176)
FAINT = (60, 70, 92)
COL = {"A": (255, 110, 92), "B": (58, 221, 150), "C": (255, 194, 70)}
NAMES = {"A": "Straight line", "B": "Deep curve", "C": "Circle arc"}
VCOL = [(96, 165, 255), (190, 125, 255), (255, 122, 190)]
SLOW = 4.0
TAUTO_SLOW = 3.0


# -- geometry helpers -----------------------------------------------------------------
class View:
    def __init__(self, xmin, xmax, ymin, ymax, box):
        bx0, by0, bx1, by1 = box
        self.s = min((bx1 - bx0) / (xmax - xmin), (by1 - by0) / (ymax - ymin))
        self.cx, self.cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        self.wx, self.wy = (xmin + xmax) / 2, (ymin + ymax) / 2

    def __call__(self, x, y):
        return self.cx + (x - self.wx) * self.s, self.cy - (y - self.wy) * self.s


RACE = View(-1.2, 21.2, -10.9, 0.6, (150, 200, 1770, 1000))
VALLEY = View(-0.8, 2 * math.pi * R_VALLEY + 0.8, -2 * R_VALLEY - 0.6, 0.9, (180, 300, 1740, 960))
_pts_cache = {}


def track_pts(key, view, step=12):
    ck = (key, id(view))
    if ck not in _pts_cache:
        tr = TRACKS[key]
        idx = list(range(0, len(tr.x), step)) + [len(tr.x) - 1]
        _pts_cache[ck] = [view(tr.x[i], tr.y[i]) for i in idx]
    return _pts_cache[ck]


def partial(pts, frac):
    n = max(2, int(len(pts) * clamp01(frac)))
    return pts[:n]


# -- shared drawing ------------------------------------------------------------------------
def heading(cv, text, sub=None, a=1.0):
    cv.text((90, 62), text, 56, alpha(WHITE, a), "bold")
    if sub:
        cv.text((92, 136), sub, 28, alpha(MUTED, a), "semibold")


def footnote(cv, text="Simulation: frictionless beads, g = 9.81 m/s\u00b2, 20 m across, 10 m down"):
    cv.text((90, 1040), text, 22, alpha(MUTED, 0.9), "regular", anchor="ls")


def chip(cv, xy, text, color, size=26, fg=BG, anchor="l"):
    w, h = cv.text_size(text, size, "bold")
    x, y = xy
    pad = size * 0.55
    if anchor == "m":
        x -= (w + 2 * pad) / 2
    cv.rect((x, y, x + w + 2 * pad, y + size * 1.55), fill=color, radius=size * 0.4)
    cv.text((x + pad, y + size * 0.78), text, size, fg, "bold", anchor="lm")
    return x + w + 2 * pad


def bead(cv, p, color, label=None, r=21, glow=True):
    if glow:
        cv.glow(p, r, color, strength=0.45)
    cv.circle(p, r, fill=color)
    cv.circle((p[0] - r * 0.3, p[1] - r * 0.32), r * 0.32, fill=(255, 255, 255, 120))
    if label:
        cv.text(p, label, r * 1.05, BG, "black", anchor="mm")


def start_finish(cv, view=RACE):
    sx, sy = view(0, 0)
    cv.text((sx, sy - 44), "START", 22, MUTED, "bold", anchor="mm")
    fx, fy = view(*FINISH)
    # chequered finish post
    for i in range(8):
        c = WHITE if i % 2 == 0 else (40, 46, 64)
        cv.rect((fx + 18, fy - 120 + i * 15, fx + 30, fy - 105 + i * 15), fill=c)
    cv.text((fx + 24, fy - 140), "FINISH", 22, MUTED, "bold", anchor="mm")


def draw_tracks(cv, keys=("A", "B", "C"), reveal=1.0, dim=(), width=9, view=RACE, rail_alpha=0.55):
    for k in keys:
        pts = partial(track_pts(k, view), reveal)
        c = COL[k]
        if k in dim:
            cv.line(pts, alpha(c, 0.13), width)
        else:
            cv.line(pts, alpha(c, rail_alpha), width)


def track_label(cv, key, a=1.0, view=RACE, big=False):
    spots = {"A": (0.47, 1), "B": (0.42, -1), "C": (0.5, 1)}
    frac, side = spots[key]
    tr = TRACKS[key]
    i = int(frac * (len(tr.x) - 1))
    p = view(tr.x[i], tr.y[i])
    nx, ny = -tr.ty[i], -tr.tx[i]          # screen-space normal (y flipped)
    off = 52 * side
    q = (p[0] + nx * off, p[1] + ny * off)
    size = 34 if big else 28
    cv.circle(q, size * 0.95, fill=alpha(COL[key], a))
    cv.text(q, key, size, alpha(BG, a), "black", anchor="mm")


def trail(cv, key, t, width=11, view=RACE):
    tr = TRACKS[key]
    i = tr.index_at(t)
    if i < 2:
        return
    step = 12
    pts = [view(tr.x[j], tr.y[j]) for j in range(0, i, step)] + [view(tr.x[i - 1], tr.y[i - 1])]
    cv.line(pts, COL[key], width)


def race_beads(cv, t, keys=("A", "B", "C"), view=RACE, trails=True):
    for k in keys:
        if trails:
            trail(cv, k, t, view=view)
    for k in sorted(keys, key=lambda k: -TRACKS[k].T):
        tr = TRACKS[k]
        p = view(*tr.at(t))
        if t >= tr.T:
            fl = clamp01(1 - (t - tr.T) / 0.6)
            if fl > 0:
                cv.circle(p, 21 + 40 * (1 - fl), outline=alpha(COL[k], fl), width=4)
        bead(cv, p, COL[k], k)


def timer_panel(cv, t, keys=("A", "B", "C"), title=None):
    x0, y0, x1 = 1290, 210, 1830
    rows = len(keys)
    cv.rect((x0, y0, x1, y0 + 70 + rows * 72), fill=alpha(PANEL, 0.92), radius=18)
    if title:
        cv.text((x0 + 26, y0 + 36), title, 24, MUTED, "bold", anchor="lm")
    order = sorted(keys, key=lambda k: TRACKS[k].T)
    for r, k in enumerate(keys):
        y = y0 + 100 + r * 72
        tr = TRACKS[k]
        done = t >= tr.T
        cv.circle((x0 + 44, y), 17, fill=COL[k])
        cv.text((x0 + 44, y), k, 19, BG, "black", anchor="mm")
        cv.text((x0 + 78, y), NAMES[k], 26, WHITE if done else MUTED, "semibold", anchor="lm")
        cv.text((x1 - 112, y), f"{min(t, tr.T):.2f} s", 30, WHITE if done else MUTED, "mono", anchor="rm")
        if done:
            place = order.index(k)
            txt = ["1st", "2nd", "3rd"][place]
            cv.rect((x1 - 96, y - 20, x1 - 26, y + 20), fill=COL[k] if place == 0 else FAINT, radius=10)
            cv.text((x1 - 61, y), txt, 22, BG if place == 0 else WHITE, "bold", anchor="mm")


def countdown(cv, t, dur, center=(1600, 330)):
    left = dur - 0.4 - t
    if 0 < left <= 3.0:
        n = int(math.ceil(left))
        f = left - (n - 1)            # 1 -> 0 within each second
        r = 92
        cv.circle(center, r, fill=alpha(PANEL, 0.95))
        a0 = -90
        cv.d.arc([(center[0] - r) * cv.k, (center[1] - r) * cv.k, (center[0] + r) * cv.k, (center[1] + r) * cv.k],
                 a0, a0 + 360 * f, fill=COL["C"], width=int(9 * cv.k))
        cv.text(center, str(n), 96, WHITE, "black", anchor="mm")


def countdown_sfx(dur):
    return [(dur - 3.4, "tick"), (dur - 2.4, "tick"), (dur - 1.4, "tick")]


# -- scene plans (durations) ------------------------------------------------------------
MAX_T = max(tr.T for tr in TRACKS.values())


def plan(sc, v):
    kind = sc["type"]
    if kind == "intro":
        return max(v + 1.2, 7.0), 1.0
    if kind == "predict":
        return v + 0.6 + 3.8, 0.3
    if kind == "race":
        voice_at = 0.9 + MAX_T + 1.0
        return voice_at + v + 0.9, voice_at
    if kind == "race_slow":
        return max(0.6 + MAX_T * SLOW + 2.2, 0.8 + v + 0.8), 0.8
    if kind == "tauto_predict":
        return v + 0.6 + 3.8, 0.3
    if kind == "tauto_race":
        voice_at = 0.7 + TAUTO_T * TAUTO_SLOW + 0.6
        return voice_at + v + 1.0, voice_at
    if kind == "outro":
        return v + 3.0, 0.4
    return v + 1.0, 0.4


def sfx(sc, dur):
    kind = sc["type"]
    if kind == "intro":
        return [(0.2, "whoosh"), (1.4, "pop"), (1.6, "pop"), (1.8, "pop")]
    if kind == "predict" or kind == "tauto_predict":
        return countdown_sfx(dur)
    if kind == "race":
        return [(0.9, "go")] + [(0.9 + tr.T, "ding") for tr in TRACKS.values()]
    if kind == "race_slow":
        return [(0.6 + tr.T * SLOW, "ding") for tr in TRACKS.values()]
    if kind == "results":
        return [(0.3, "whoosh")]
    if kind == "tauto_race":
        t = 0.7 + TAUTO_T * TAUTO_SLOW
        return [(0.7, "go"), (t, "ding"), (t + 2 * TAUTO_T * TAUTO_SLOW, "ding"),
                (t + 4 * TAUTO_T * TAUTO_SLOW, "ding")]
    if kind == "history":
        return [(dur * f, "pop") for f in (0.02, 0.26, 0.5, 0.74)]
    if kind == "outro":
        return [(0.2, "whoosh")]
    return []


# -- frames ---------------------------------------------------------------------------------
def background(sc, cv):
    # faint grid on every scene
    for x in range(0, 1921, 80):
        cv.line([(x, 0), (x, 1080)], (255, 255, 255, 7), 1, caps=False)
    for y in range(0, 1081, 80):
        cv.line([(0, y), (1920, y)], (255, 255, 255, 7), 1, caps=False)


def frame(sc, t, dur, cv):
    globals()["f_" + sc["type"]](sc, t, dur, cv)


def f_intro(sc, t, dur, cv):
    reveal = ease_in_out(t / 1.3)
    a_head = ease_out((t - 0.2) / 0.6)
    heading(cv, sc.get("heading", ""), sc.get("sub"), a_head)
    draw_tracks(cv, reveal=reveal)
    if t > 1.0:
        start_finish(cv)
    for i, k in enumerate("ABC"):
        a = ease_out((t - 1.4 - 0.2 * i) / 0.35)
        if a > 0:
            track_label(cv, k, a)
    if t > 1.3:
        p = RACE(0, 0)
        s = ease_out((t - 1.3) / 0.4)
        bead(cv, p, WHITE, None, r=21 * s)
    footnote(cv)


def f_predict(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    draw_tracks(cv)
    start_finish(cv)
    for k in "ABC":
        track_label(cv, k, big=True)
    bead(cv, RACE(0, 0), WHITE)
    # legend cards appear one by one while each track is described
    talk = max(1.0, dur - 4.2)
    descs = {"A": "Straight: the shortest path", "B": "Deep curve: dips below the finish",
             "C": "Circle arc: steep, then flat"}
    for i, k in enumerate("ABC"):
        a = ease_out((t - 0.3 - talk * (0.08 + 0.26 * i)) / 0.4)
        if a <= 0:
            continue
        y = 210 + i * 70
        cv.rect((1180, y, 1830, y + 56), fill=alpha(PANEL, 0.92 * a), radius=14)
        cv.circle((1212, y + 28), 17, fill=alpha(COL[k], a))
        cv.text((1212, y + 28), k, 19, alpha(BG, a), "black", anchor="mm")
        cv.text((1246, y + 28), descs[k], 26, alpha(WHITE, a), "semibold", anchor="lm")
    if dur - t <= 3.6:
        a = ease_out((3.6 - (dur - t)) / 0.3)
        cv.text((960, 1000), "Comment A, B or C before the countdown ends", 34, alpha(COL["C"], a), "bold", anchor="mm")
        countdown(cv, t, dur, center=(1505, 560))
    else:
        footnote(cv)


def f_race(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    draw_tracks(cv)
    start_finish(cv)
    rt = t - 0.9
    if -0.9 < rt < 0.35:
        a = 1 - clamp01((rt - 0.05) / 0.3)
        if rt >= -0.05:
            cv.text((960, 560), "GO", 150, alpha(WHITE, a), "black", anchor="mm")
    race_beads(cv, max(0.0, rt))
    timer_panel(cv, max(0.0, rt), title="REAL TIME")
    footnote(cv)


def f_race_slow(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    draw_tracks(cv)
    start_finish(cv)
    rt = max(0.0, (t - 0.6) / SLOW)
    race_beads(cv, rt)
    timer_panel(cv, rt, title=f"SLOW MOTION \u00d7{SLOW:g}")
    footnote(cv)


def f_results(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    keys = sorted("ABC", key=lambda k: TRACKS[k].T)
    x0, x1 = 520, 1600
    tmax = 3.4
    for r, k in enumerate(keys):
        tr = TRACKS[k]
        y = 300 + r * 170
        g = ease_out((t - 0.3 - 0.25 * r) / 0.9)
        cv.text((x0 - 40, y + 40), f"{['1st', '2nd', '3rd'][r]}", 40, WHITE if r == 0 else MUTED, "bold", anchor="rm")
        cv.rect((x0, y, x1, y + 80), fill=alpha(PANEL, 0.9), radius=16)
        w = (x1 - x0) * tr.T / tmax * g
        if w > 20:
            cv.rect((x0, y, x0 + w, y + 80), fill=COL[k], radius=16)
        cv.text((x0 + 26, y + 40), f"{k}  {NAMES[k]}", 32, BG, "bold", anchor="lm")
        if g > 0.95:
            cv.text((x0 + w + 20, y + 40), f"{tr.T:.2f} s", 36, WHITE, "mono", anchor="lm")
            cv.text((x0 + w + 20, y + 82), f"track {tr.length:.1f} m", 22, MUTED, "semibold", anchor="lm")
    a = ease_out((t - 2.2) / 0.5)
    if a > 0:
        cv.text((960, 900), "Shortest \u2260 fastest", 64, alpha(COL["C"], a), "black", anchor="mm")


def f_why(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    draw_tracks(cv, dim=("C",))
    start_finish(cv)
    # slow loop of A vs B with speed arrows and drop lines
    period = MAX_T * 3.0 + 1.6
    rt = clamp01(((t % period) - 0.4) / (MAX_T * 3.0)) * MAX_T
    for k in "AB":
        trail(cv, k, rt)
    sx, sy = RACE(0, 0)
    for k in "AB":
        tr = TRACKS[k]
        x, y = tr.at(rt)
        p = RACE(x, y)
        cv.dashed((sx, p[1]), (p[0], p[1]), alpha(COL[k], 0.5), 2)
        v = tr.speed(rt)
        tx, ty = tr.tangent(rt)
        L = v * 9
        cv.arrow(p, (p[0] + tx * L, p[1] - ty * L), WHITE, 6, 22)
        bead(cv, p, COL[k], k)
        if k == "A":
            cv.text((p[0] + 24, p[1] - 30), f"{v:4.1f} m/s", 26, COL[k], "mono", anchor="lb")
        else:
            cv.text((p[0] - 30, p[1] + 26), f"{v:4.1f} m/s", 26, COL[k], "mono", anchor="rt")
    cv.dashed((sx - 60, sy), (sx + 1500, sy), alpha(WHITE, 0.25), 2)
    # formula card
    cv.rect((1240, 210, 1830, 420), fill=alpha(PANEL, 0.94), radius=18)
    cv.text((1270, 250), "Speed depends only on the drop", 28, MUTED, "semibold", anchor="lm")
    cv.text((1270, 320), "v = \u221a(2 g h)", 56, WHITE, "bold", anchor="lm")
    a = ease_out((t - dur * 0.55) / 0.5)
    cv.text((1270, 385), "Same drop \u2192 same 14.0 m/s at the finish", 24, alpha(COL["C"], a), "semibold", anchor="lm")
    footnote(cv)


def f_wheel(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    draw_tracks(cv, keys=("B",), rail_alpha=0.25)
    start_finish(cv)
    lx0, ly = RACE(-1.0, 0)
    lx1, _ = RACE(21.0, 0)
    cv.line([(lx0, ly), (lx1, ly)], alpha(WHITE, 0.5), 4)
    roll = ease_in_out((t - 0.6) / max(1.0, dur * 0.6))
    th = roll * THETA_END
    # traced curve so far
    n = 160
    pts = [RACE(R_CYC * (a - math.sin(a)), -R_CYC * (1 - math.cos(a))) for a in [th * i / n for i in range(n + 1)]]
    cv.line(pts, COL["B"], 11)
    c = RACE(R_CYC * th, -R_CYC)
    r = R_CYC * RACE.s
    cv.circle(c, r, outline=alpha(WHITE, 0.8), width=5)
    for k in range(6):
        a = th + k * math.pi / 3
        cv.line([c, (c[0] - math.sin(a) * r, c[1] - math.cos(a) * r)], alpha(WHITE, 0.25), 3)
    p = RACE(R_CYC * (th - math.sin(th)), -R_CYC * (1 - math.cos(th)))
    cv.line([c, p], alpha(WHITE, 0.8), 4)
    cv.circle(c, 7, fill=WHITE)
    bead(cv, p, COL["B"], "B")
    a = ease_out((t - dur * 0.72) / 0.5)
    if a > 0:
        cv.rect((150, 800, 700, 940), fill=alpha(PANEL, 0.94 * a), radius=18)
        cv.text((180, 840), "Cycloid", 44, alpha(COL["B"], a), "bold", anchor="lm")
        cv.text((180, 900), "the path of a point on a rolling wheel", 26, alpha(WHITE, a), "semibold", anchor="lm")
    footnote(cv, "The wheel rolls along the underside of the line; its rim traces track B exactly")


HISTORY = [
    ("1638", "Galileo", "shows a circle arc beats a straight ramp, and suspects the arc is fastest", COL["C"]),
    ("1696", "Johann Bernoulli", "challenges Europe's mathematicians to find the curve of fastest descent", WHITE),
    ("1697", "Newton, Leibniz, L'H\u00f4pital, Jakob Bernoulli", "all find it. Newton reportedly solves it overnight", WHITE),
    ("Name", "Brachistochrone", "Greek brachistos (shortest) + chronos (time)", COL["B"]),
]


def f_history(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    # faint cycloid behind the cards
    cv.line(track_pts("B", RACE), alpha(COL["B"], 0.10), 9)
    for i, (year, who, what, c) in enumerate(HISTORY):
        a = ease_out((t - dur * (0.02 + 0.24 * i)) / 0.45)
        if a <= 0:
            continue
        y = 250 + i * 175
        dx = (1 - a) * 60
        cv.rect((200 + dx, y, 1720 + dx, y + 140), fill=alpha(PANEL, 0.95 * a), radius=20)
        cv.text((250 + dx, y + 70), year, 44, alpha(c, a), "black", anchor="lm")
        cv.text((470 + dx, y + 48), who, 36, alpha(WHITE, a), "bold", anchor="lm")
        cv.text((470 + dx, y + 98), what, 28, alpha(MUTED, a), "semibold", anchor="lm")


def valley_line(cv, a=1.0):
    step = 15
    pts = [VALLEY(VALLEY_X[i], VALLEY_Y[i]) for i in range(0, len(VALLEY_X), step)] + [VALLEY(VALLEY_X[-1], VALLEY_Y[-1])]
    cv.line(pts, alpha(COL["B"], 0.55 * a), 9)
    bx, by = VALLEY(VALLEY_CX, -2 * R_VALLEY)
    cv.dashed((bx, by - 330), (bx, by + 40), alpha(WHITE, 0.3), 3)
    cv.text((bx, by + 62), "BOTTOM", 22, MUTED, "bold", anchor="mm")


def f_tauto_predict(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    valley_line(cv)
    for i, b in enumerate(VALLEY_BEADS):
        p = VALLEY(*b.start)
        s = ease_out((t - 0.3 - 0.3 * i) / 0.4)
        if s > 0:
            cv.dashed((p[0], p[1]), (p[0] - 110, p[1]), alpha(VCOL[i], 0.5), 2)
            bead(cv, p, VCOL[i], str(i + 1), r=22 * s)
    if dur - t <= 3.6:
        a = ease_out((3.6 - (dur - t)) / 0.3)
        cv.text((960, 1010), "Which reaches the bottom first? Comment 1, 2, 3 or tie", 34,
                alpha(COL["C"], a), "bold", anchor="mm")
        countdown(cv, t, dur, center=(1640, 230))
    else:
        footnote(cv, "Same cycloid shape as track B, now a full valley")


def f_tauto_race(sc, t, dur, cv):
    heading(cv, sc.get("heading", ""), sc.get("sub"))
    valley_line(cv)
    rt = max(0.0, (t - 0.7) / TAUTO_SLOW)
    bx, by = VALLEY(VALLEY_CX, -2 * R_VALLEY)
    # flash at each simultaneous arrival
    k = round(rt / (2 * TAUTO_T) - 0.5)
    arr = (2 * k + 1) * TAUTO_T
    d = abs(rt - arr) * TAUTO_SLOW
    if d < 0.6 and rt > 0.5 * TAUTO_T:
        f = 1 - d / 0.6
        cv.circle((bx, by), 40 + 60 * (1 - f), outline=alpha(WHITE, f), width=5)
    for i, b in enumerate(VALLEY_BEADS):
        bead(cv, VALLEY(*b.at(rt)), VCOL[i], str(i + 1))
    cv.rect((1440, 200, 1830, 270), fill=alpha(PANEL, 0.92), radius=14)
    cv.text((1465, 235), f"SLOW MOTION \u00d7{TAUTO_SLOW:g}", 24, MUTED, "bold", anchor="lm")
    if rt >= TAUTO_T:
        a = ease_out((rt - TAUTO_T) * TAUTO_SLOW / 0.4)
        cv.text((960, 1010), f"All three: {TAUTO_T:.2f} s to the bottom", 36, alpha(WHITE, a), "bold", anchor="mm")
    else:
        footnote(cv, "Each bead starts from rest at a different height")


def f_outro(sc, t, dur, cv):
    a = ease_out(t / 0.6)
    cv.text((960, 250), "The fastest path isn't the shortest one", 62, alpha(WHITE, a), "black", anchor="mm")
    b = ease_out((t - 0.8) / 0.6)
    if b > 0:
        cv.rect((460, 380, 1460, 760), fill=alpha(PANEL, 0.95 * b), radius=24)
        cv.text((510, 430), "NEXT PUZZLE", 26, alpha(COL["C"], b), "bold", anchor="lm")
        cv.text((510, 490), "Dropped vs. fired sideways: which lands first?", 34, alpha(WHITE, b), "bold", anchor="lm")
        # tiny illustration: table edge, one ball drops, one flies in a parabola
        gx, gy = 560, 720
        cv.line([(gx, gy), (1400, gy)], alpha(MUTED, b), 3)
        cv.line([(gx + 40, 560), (gx + 140, 560), (gx + 140, gy)], alpha(MUTED, 0.6 * b), 3)
        pts = [(gx + 140 + 600 * s, 560 + 160 * s * s) for s in [i / 30 for i in range(31)]]
        cv.dashed((gx + 140, 560), (gx + 140, gy - 20), alpha(COL["A"], b), 3)
        cv.line(pts, alpha(COL["B"], 0.6 * b), 3)
        bead(cv, (gx + 140, 560), COL["A"], None, r=16, glow=False)
        bead(cv, (gx + 170, 562), COL["B"], None, r=16, glow=False)
        cv.text((1000, 640), "?", 90, alpha(WHITE, b), "black", anchor="mm")
    c = ease_out((t - 1.6) / 0.6)
    if c > 0:
        chip(cv, (960, 850), "Subscribe to call the next one first", COL["A"], size=34, fg=WHITE, anchor="m")


# -- thumbnails ---------------------------------------------------------------------------------
THUMB = View(-0.8, 21.0, -10.8, 0.5, (300, 250, 1240, 660))


def thumbnail(name, cv):
    # cv is 1280x720
    for x in range(0, 1281, 64):
        cv.line([(x, 0), (x, 720)], (255, 255, 255, 8), 1, caps=False)
    t_snap = TRACKS["B"].T * 0.97          # one real instant of the race
    if name == "which-wins":
        for k in "ACB":
            cv.line(track_pts(k, THUMB, step=20), COL[k], 16)
        t_mid = 2.0          # one real instant: B leads, then C, then A
        for k in "ACB":
            bead(cv, THUMB(*TRACKS[k].at(t_mid)), COL[k], k, r=34)
        cv.text((44, 78), "WHICH IS", 104, WHITE, "black", anchor="lm")
        cv.text((44, 186), "FASTEST?", 104, COL["C"], "black", anchor="lm")
        chip(cv, (48, 560), "SAME START", PANEL, 32, WHITE)
        chip(cv, (48, 626), "SAME FINISH", PANEL, 32, WHITE)
    elif name == "shortest-loses":
        for k in "AB":
            cv.line(track_pts(k, THUMB, step=20), COL[k], 18)
        bead(cv, THUMB(*TRACKS["A"].at(t_snap)), COL["A"], "A", r=36)
        bead(cv, THUMB(*TRACKS["B"].at(t_snap)), COL["B"], "B", r=36)
        cv.text((44, 78), "SHORTEST PATH", 96, WHITE, "black", anchor="lm")
        cv.text((44, 186), "LOSES", 104, COL["A"], "black", anchor="lm")
        chip(cv, (48, 610), "THE CURVE WINS", COL["B"], 36, BG)
