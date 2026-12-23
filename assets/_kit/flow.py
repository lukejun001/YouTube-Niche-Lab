"""How well sentences follow on from each other: the change in speed, pitch and loudness from one sentence to the next, and
how evenly the speed runs inside them. A person reading a story changes a little all the time and rarely jumps."""
import re

import numpy as np

import pacing
from audio import SR


def pitch(a):
    """[(time, Hz)] of the clearly voiced 40 ms pieces, every 20 ms."""
    n, step, out = int(.04 * SR), int(.02 * SR), []
    gate = np.percentile(np.abs(a), 90) * .25
    for i in range(0, len(a) - n, step):
        x = a[i:i + n] - a[i:i + n].mean()
        if np.sqrt((x ** 2).mean()) < gate:
            continue
        c = np.fft.irfft(np.abs(np.fft.rfft(x, 4096)) ** 2)[:n]
        q = SR // 300 + c[SR // 300:SR // 65].argmax()
        if c[q] > .5 * c[0]:
            out.append((i / SR, SR / q))
    return np.array(out).reshape(-1, 2)


def sentences(words):
    out, cur = [], []
    for w in words:
        cur.append(w)
        if re.search(r"[.!?][\"')]*$", w["w"]):
            out.append(cur)
            cur = []
    return [s for s in out + ([cur] if cur else []) if s]


def measure(a, sents, near=3.):
    """sents: lists of {"w", "start", "end"}, one per sentence, all of one speaker. Joins over `near` seconds apart are not counted."""
    import pace
    row, p = [], pitch(a)
    base = np.median(p[:, 1])
    st = 12 * np.log2(p[:, 1] / base)
    for s in sents:
        t0, t1 = s[0]["start"], s[-1]["end"] + .05
        x = a[int(t0 * SR):int(t1 * SR)]
        k = (p[:, 0] >= t0) & (p[:, 0] <= t1) & (np.abs(st) < 10)
        if sum(pacing.syllables(w["w"]) for w in s) < 4 or k.sum() < 8:
            row.append(None)
            continue
        row.append(dict(t0=t0, t1=t1, speed=sum(pacing.syllables(w["w"]) for w in s) / pace.talking(a, t0, t1), pitch=float(np.median(st[k])),
                        loud=20 * np.log10(np.sqrt(np.mean(x[np.abs(x) > np.percentile(np.abs(x), 40)] ** 2)) + 1e-9)))
    j = [(x, y) for x, y in zip(row, row[1:]) if x and y and y["t0"] - x["t1"] < near]
    inside = []
    for s in sents:
        g = [s[i:i + 3] for i in range(0, len(s) - 2, 3)]
        r = [sum(pacing.syllables(w["w"]) for w in c) / pace.talking(a, c[0]["start"], c[-1]["end"]) for c in g]
        inside += [abs(np.log(y / x)) for x, y in zip(r, r[1:])]
    q = lambda v: [round(float(np.percentile(v, n)), 2) for n in (50, 90)] if len(v) else None  # noqa: E731
    return dict(joins=len(j), speed=q([100 * (np.exp(abs(np.log(y["speed"] / x["speed"]))) - 1) for x, y in j]), pitch=q([abs(y["pitch"] - x["pitch"]) for x, y in j]),
                loud=q([abs(y["loud"] - x["loud"]) for x, y in j]), inside=q([100 * (np.exp(v) - 1) for v in inside]))
