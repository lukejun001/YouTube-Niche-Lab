"""Read some of the script faster and some of it slower.

    voice = {"syllables": 4.9, ...}                      # the narrator's normal speed, syllables a second
    line  = {"say": "...", "pace": 1.15}                # this line at 1.15 x that speed; .8 = slow and heavy
    line  = {"say": "...", "within": {"behind bars": .75}}   # only these words

The speech model takes directions about speed as a hint and wanders by itself, so its speed is measured line by line and
corrected. Pitch does not change. As when a person talks slower, the vowels take most of the change and the consonants
little, silence none. (Method: WSOLA, short overlapping windows laid down closer together or further apart.)"""
import numpy as np

import align
import pacing
from audio import SR

HOP = int(.01 * SR)
LIMIT = (.72, 1.38)              # a line's length may change by this much; beyond that it starts to sound processed


def _frames(a):
    """Per 10 ms: how much of a tempo change this sound should take (vowel 1, consonant .3, silence 0)."""
    n = len(a) // HOP
    pad = np.concatenate([np.zeros(HOP, np.float32), a, np.zeros(3 * HOP, np.float32)])
    x = np.stack([pad[i * HOP:i * HOP + 3 * HOP] for i in range(n)]) if n else np.zeros((0, 3 * HOP))
    e = np.sqrt((x ** 2).mean(1) + 1e-12)
    ref = np.percentile(e, 95) + 1e-9
    y = x - x.mean(1, keepdims=True)
    c = np.fft.irfft(np.abs(np.fft.rfft(y, 4096, axis=1)) ** 2, axis=1)
    voiced = np.clip(c[:, SR // 320:SR // 65].max(1) / (c[:, 0] + 1e-9) * 1.7 - .35, 0, 1)
    jump = np.clip(np.abs(np.diff(np.log(e + ref * .01), prepend=np.log(e[:1] + ref * .01))) / .5, 0, 1)      # an attack stays sharp
    w = (.3 + .7 * voiced * (1 - .7 * jump)) * np.clip((e / ref - .03) / .05, 0, 1)
    return np.convolve(w, np.ones(3) / 3, "same") if n > 3 else w


def stretch(a, parts):
    """parts: [(from s, to s, how much longer)]. Returns the sound and a function from old times to new ones."""
    w = _frames(a)
    n, m = len(w), np.ones(len(w))
    for t0, t1, f in parts:
        i, j = max(0, int(t0 * SR / HOP)), min(n, int(np.ceil(t1 * SR / HOP)))
        if j - i < 3 or w[i:j].sum() < 1:
            continue
        talk = float((w[i:j] > .05).sum())                    # the whole change is carried by the frames with sound in them
        m[i:j] = np.clip(1 + (f - 1) * talk * w[i:j] / w[i:j].sum(), .5, 1.9)
    if n > 5:
        m = np.convolve(np.pad(m, 2, "edge"), np.ones(5) / 5, "valid")
    old = np.arange(n + 1) * HOP
    new = np.concatenate([[0], np.cumsum(m * HOP)])
    size = int(new[-1])
    win, step, seek = int(.04 * SR) // 2 * 2, int(.02 * SR), int(.008 * SR)
    han = .5 - .5 * np.cos(2 * np.pi * np.arange(win) / win)
    src = np.concatenate([np.zeros(win), a.astype(np.float64), np.zeros(2 * win + seek)])
    out, norm, prev = np.zeros(size + 2 * win), np.zeros(size + 2 * win), None
    for o in range(0, size + step, step):
        at = int(np.interp(o, new, old)) + win // 2           # window centred on the moment it stands for
        if prev is not None:
            want = src[prev + step:prev + step + win]         # what would follow by itself
            lo = max(0, at - seek)
            area = src[lo:at + seek + win]
            k = len(area) - win + 1
            if k > 1 and np.abs(want).max() > 1e-4:
                size_f = 1 << int(np.ceil(np.log2(len(area) + win)))
                cc = np.fft.irfft(np.fft.rfft(area, size_f) * np.conj(np.fft.rfft(want, size_f)), size_f)[:k]
                en = np.concatenate([[0], np.cumsum(area ** 2)])
                at = lo + int(np.argmax(cc / np.sqrt(en[win:win + k] - en[:k] + 1e-6)))
        out[o:o + win] += src[at:at + win] * han
        norm[o:o + win] += han
        prev = at
    y = out / np.maximum(norm, 1e-3)
    y = y[win // 2:win // 2 + size].astype(np.float32)
    return y, lambda t: float(np.interp(t * SR, old, new)) / SR


def talking(a, t0, t1):
    """Seconds of sound between two moments, pauses taken out."""
    x = a[int(t0 * SR):int(t1 * SR)]
    return max(.2, (t1 - t0) - sum(e - s for s, e in pacing.silences(x, .1))) if len(x) > 40 * HOP // 10 else max(.2, t1 - t0)


def speeds(a, lines, timed):
    """Syllables a second of each line, without its pauses."""
    out, k = [], 0
    for ln in lines:
        n = len(ln["say"].split())
        w = timed[k:k + n]
        out.append(sum(pacing.syllables(x) for x in ln["say"].split()) / talking(a, w[0]["start"], w[-1]["end"] + .08))
        k += n
    return out


def _factor(have, rate, p):
    """How much longer a stretch gets. A slow line the voice already reads slower is left alone, and so is a fast one."""
    f = float(np.clip(have / (rate * p), *LIMIT))
    return max(1., f) if p < .95 else min(1., f) if p > 1.05 else f


def contour(w, words, i, first):
    """A narrator goes into a phrase quickly, takes time over figures and doesn't drag the last word (measured: fern-pacing.md)."""
    last = i == len(words) - 1 or words[i + 1][1]
    f = .8 if last else .84 if first else .93 if i and words[i - 1][1] else 1.
    return f * (1.12 if any(c.isdigit() for c in w) or w.lower().strip(".,") in NUMBERS else 1.)


NUMBERS = set("two three four five six seven eight nine ten twelve thirteen fifteen sixteen eighteen twenty thirty forty hundred thousand million "
              "twenty-two twenty-five thirty-three forty-five forty-six quarter".split())


def apply(a, lines, timed, rate, shaped=False):
    """Give every line the speed the script asks for: rate x "pace", and "within" for single words. Returns sound and word times.
    shaped: also give each phrase its shape, quick in and slower on figures."""
    parts, k = [], 0
    for ln, have in zip(lines, speeds(a, lines, timed)):
        words = ln["say"].split()
        w = timed[k:k + len(words)]
        k += len(words)
        cut = [(0, len(words), _factor(have, rate, float(ln.get("pace", 1))))]
        for phrase, p in (ln.get("within") or {}).items():
            j = align.find(w, phrase)
            if j is None:
                raise SystemExit(f"! \"within\": {phrase!r} is not in the line {ln['say']!r}")
            e = j + len(phrase.split())
            i, n, g = next(c for c in cut if c[0] <= j < c[1])
            cut.remove((i, n, g))
            cut += [c for c in ((i, j, g), (j, e, _factor(have, rate, p)), (e, n, g)) if c[1] > c[0]]
        cut.sort()
        starts = [(x, j == 0 or w[j]["start"] - w[j - 1]["end"] > .18) for j, x in enumerate(words)]
        shape = [contour(x, starts, j, starts[j][1]) for j, x in enumerate(words)]
        long = [max(.05, x["end"] - x["start"]) for x in w]
        even = sum(long) / sum(x * y for x, y in zip(shape, long))        # the shape moves time around inside the line, it adds none
        for i, n, g in cut:
            for j in range(i, n) if shaped else [i]:
                to_ = j + 1 if shaped else n
                parts.append((w[j]["start"], w[to_]["start"] if to_ < len(w) else w[-1]["end"] + .15,
                              g * (shape[j] * even if shaped else 1)))
    b, to = stretch(a, parts)
    return b, [{**x, "start": to(x["start"]), "end": to(x["end"])} for x in timed], parts
