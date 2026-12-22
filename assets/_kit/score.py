"""A composed score from recorded instruments, cut to the film's own scene lengths.

build(scenes) with scenes = [(mood, seconds)] returns one stereo-safe mono track; each mood starts on its scene.
The notes are played on real piano and piano-string recordings from the sound catalogue (sounds.py), re-pitched;
beds are recorded drones tuned to the key. The string pad and low pulse are synthesized. Everything sits in D minor
until the ending, which opens to D major. Nothing here is copied from another film.
"""
import math

import numpy as np

SR = 44100
PIANO, PLUCK, LOWHIT = 1487, 2204, 2203                         # recorded B3 piano key, muted string pick, low string impact
DRONES = {"ice": 5945, "longing": 2187, "tension": 1749, "solemn": 2186}
N = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}


def midi(n):
    return 12 * (int(n[-1]) + 1) + N[n[:-1]]


def _load(rid):
    import soundfile as sf
    import sounds
    a, sr = sf.read(str(sounds.audio_path(rid)), dtype="float32", always_2d=True)
    a = a.mean(1)
    return np.interp(np.arange(int(len(a) * SR / sr)) * sr / SR, np.arange(len(a)), a).astype(np.float32) if sr != SR else a


def pitch_of(a, lo=40, hi=700):
    """Fundamental (Hz) of the steadiest part of a recording."""
    i = int(np.argmax(np.abs(a[: SR * 2]))) + int(.12 * SR)
    x = a[i:i + 16384]
    x = np.pad(x, (0, max(0, 16384 - len(x)))) * np.hanning(16384)
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, 65536)) ** 2)
    k0, k1 = int(SR / hi), int(SR / lo)
    k = k0 + int(np.argmax(ac[k0:k1] * np.linspace(1, .85, k1 - k0)))
    y0, y1, y2 = ac[k - 1:k + 2]
    d = y0 - 2 * y1 + y2
    return SR / (k + (float(np.clip(.5 * (y0 - y2) / d, -.5, .5)) if abs(d) > 1e-12 else 0.0))


def repitch(a, ratio, n):
    m = min(n, int((len(a) - 2) / ratio))
    x = np.arange(m) * ratio
    i = x.astype(np.int64)
    f = (x - i).astype(np.float32)
    return a[i] * (1 - f) + a[i + 1] * f


def _filter(a, shape):
    m = 1 << int(np.ceil(np.log2(len(a) + 2048)))               # a power of two: some lengths are 100x slower
    return np.fft.irfft(np.fft.rfft(a, m) * shape(np.fft.rfftfreq(m, 1 / SR)), m)[: len(a)].astype(np.float32)


def lowpass(a, hz, order=2):
    return _filter(a, lambda f: 1 / (1 + (f / hz) ** (2 * order)) ** .5)


def highpass(a, hz, order=2):
    return _filter(a, lambda f: 1 - 1 / (1 + (f / hz) ** (2 * order)) ** .5)


def room(a, sec=3.2, mix=.35, seed=2, dark=3200):
    """A long dark hall, by convolution."""
    r = np.random.RandomState(seed)
    n = int(sec * SR)
    ir = r.standard_normal(n).astype(np.float32) * np.exp(-6.2 * np.arange(n) / n) * np.minimum(1, np.arange(n) / (.02 * SR))
    ir = lowpass(ir, dark, 1)
    ir /= np.sqrt(np.sum(ir ** 2))
    m = 1 << int(np.ceil(np.log2(len(a) + n)))
    w = np.fft.irfft(np.fft.rfft(a, m) * np.fft.rfft(ir, m), m)[: len(a)].astype(np.float32)
    return a * (1 - mix * .5) + w * mix


class Kit:
    def __init__(self):
        self.src, self.notes = {}, {}

    def get(self, rid):
        if rid not in self.src:
            a = _load(rid)
            on = np.nonzero(np.abs(a) > .02 * np.max(np.abs(a)))[0]
            a = a[max(0, on[0] - 60):]
            a = a / np.max(np.abs(a))
            self.src[rid] = (a, 69 + 12 * math.log2(pitch_of(a) / 440))
        return self.src[rid]

    def note(self, rid, m, sec, vel=1.0, soft=2200):
        key = (rid, m, sec, soft, round(vel * 4))                # louder notes are also brighter, in four steps
        if key in self.notes:
            return self.notes[key] * vel
        a, base = self.get(rid)
        while m - base > 14:                                    # stay close to the recording: use a nearer octave of it
            base += 12
        b = repitch(a, 2 ** ((m - base) / 12), int(sec * SR))
        t = np.arange(len(b)) / SR
        b = b * np.exp(-t * 1.1) * np.clip((len(b) / SR - t) / .25, 0, 1)
        n = np.zeros(int(sec * SR), np.float32)
        n[: len(b)] = b
        self.notes[key] = lowpass(n, soft * (.6 + .6 * vel), 1)
        return self.notes[key] * vel


def pad(notes, sec, bright=900, seed=1, attack=2.5):
    """A string section: detuned saws, slow bow, moving filter."""
    n = int(sec * SR)
    t = np.arange(n) / SR
    r = np.random.RandomState(seed)
    out = np.zeros(n, np.float32)
    for m in notes:
        f = 440 * 2 ** ((m - 69) / 12)
        for k in range(5):
            vib = 1 + .0022 * np.sin(2 * np.pi * (4.6 + r.rand()) * t + r.rand() * 6) + (r.rand() - .5) * .007
            ph = np.cumsum(f * vib) / SR + r.rand()
            out += ((ph % 1) * 2 - 1).astype(np.float32) / len(notes) / 5
    out = lowpass(out, bright, 1)
    env = np.minimum(1, t / attack) * np.minimum(1, np.maximum(0, (sec - t) / 2.2)) * (.82 + .18 * np.sin(2 * np.pi * t / 7.5 + seed))
    return (out * env).astype(np.float32)


def pulse(sec, bpm, m=38, div=2, seed=0):
    """A low heartbeat of a synth: felt more than heard."""
    n = int(sec * SR)
    out = np.zeros(n, np.float32)
    step = 60 / bpm / div
    f = 440 * 2 ** ((m - 69) / 12)
    k = 0
    while k * step < sec:
        i, d = int(k * step * SR), int(.32 * SR)
        t = np.arange(d) / SR
        s = (np.sin(2 * np.pi * f * t) + .35 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 13) * np.minimum(1, t / .006) * (1 if k % div == 0 else .55)
        s = s[: max(0, n - i)]
        out[i:i + len(s)] += s.astype(np.float32)
        k += 1
    return out


def bed(kit, name, sec, m=38, seed=0):
    if name not in kit.notes:
        kit.notes[name] = highpass(kit.get(DRONES[name])[0], 45)
    a = kit.notes[name]
    n = int(sec * SR)
    x = 2 * SR
    out = np.zeros(n + x, np.float32)
    pos, start = 0, int(((seed * .37) % .5) * max(0, len(a) - n - x))
    while pos < n:
        seg = a[start:start + n + x - pos].copy()
        if len(seg) < 2 * x:
            break
        f = np.minimum(1, np.arange(len(seg)) / x) * np.minimum(1, (len(seg) - np.arange(len(seg))) / x)
        out[pos:pos + len(seg)] += seg * f
        pos += len(seg) - x
        start = 0
    out = out[:n]
    return out / (np.sqrt(np.mean(out ** 2)) + 1e-9) * .1


Dm, Bb, F_, C_, Gm, A_ = ("D3 A3 F4", "A#2 F3 D4", "F3 C4 A4", "C3 G3 E4", "G2 D3 A#3", "A2 E3 C#4")
D_, G_, Bm = ("D3 A3 F#4", "G2 D3 B3", "B2 F#3 D4")
MOODS = {
    # chords, bpm, piano pattern (eighths; index into chord tones, None = rest), levels
    "mystery": dict(ch=[Dm, Dm, Bb, A_], bpm=66, pat=[2, None, None, 1, None, None, 0, None], piano=.75, pad=.30, bed=("ice", .55), pulse=(.0, .55), oct=12),
    "voyage": dict(ch=[Dm, Bb, F_, C_], bpm=84, pat=[0, 1, 2, 1, 3, 1, 2, 1], piano=.60, pad=.50, bed=("longing", .35), pulse=(.45, .55), oct=0),
    "low": dict(ch=[Dm, Dm, Gm, A_], bpm=58, pat=[0, None, None, None, None, None, None, None], piano=.60, pad=.30, bed=("tension", .85), pulse=(.75, .95), oct=-12),
    "idea": dict(ch=[Dm, F_, C_, Gm], bpm=96, pat=[0, 2, 1, 2, 3, 2, 1, 2], piano=.35, pluck=.55, pad=.32, bed=("ice", .22), pulse=(.35, .6), oct=12),
    "warm": dict(ch=[F_, C_, Dm, Bb], bpm=76, pat=[0, None, 1, 2, None, 3, 2, None], piano=.75, pad=.45, bed=("solemn", .20), pulse=(0, .2), oct=0),
    "voyage2": dict(ch=[Dm, Bb, Gm, A_], bpm=92, pat=[0, 1, 2, 3, 2, 1, 3, 1], piano=.62, pad=.75, bed=("longing", .40), pulse=(.6, 1.0), oct=0),
    "ending": dict(ch=[D_, G_, Bm, G_], bpm=60, pat=[0, None, 1, None, 2, None, 3, None], piano=.95, pad=.55, bed=("ice", .28), pulse=(0, 0), oct=0),
}


def scene(kit, mood, sec, seed=0):
    c = MOODS[mood]
    n = int((sec + 2.5) * SR)                                  # tail rings into the next scene
    out, wet = np.zeros(n, np.float32), np.zeros(n, np.float32)
    beat = 60 / c["bpm"] / 2
    bar = 8 * beat
    r = np.random.RandomState(seed + 5)
    k = 0
    while k * bar < sec - .4:
        ch = [midi(x) for x in c["ch"][k % len(c["ch"])].split()]
        tones = sorted(ch) + [sorted(ch)[0] + 12]
        t0 = k * bar
        length = min(bar + 1.8, sec + 1.5 - t0)
        p = pad(ch + [ch[0] - 12], length, 700 + 500 * min(1, k / 4), seed + k, 1.1) * c["pad"]
        i = int(t0 * SR)
        p = p[: n - i]
        wet[i:i + len(p)] += p
        for j, q in enumerate(c["pat"]):
            t = t0 + j * beat + r.uniform(-.008, .012)
            if q is None or t > sec - .3 or t < 0:
                continue
            vel = (.95 if j == 0 else .62) * r.uniform(.88, 1.08) * min(1, .55 + .15 * k)
            m = tones[q] + c["oct"]
            for rid, lv, oc, soft in ((PIANO, c["piano"], 0, 2000), (PLUCK, c.get("pluck", 0), -12, 2600)):
                if lv:
                    s = kit.note(rid, m + oc, 3.6, vel * lv, soft)
                    i = int(t * SR)
                    s = s[: n - i]
                    wet[i:i + len(s)] += s * .30
        if k % 2 == 0 and c["pulse"][1] > .5:
            if "hit" not in kit.notes:
                kit.notes["hit"] = lowpass(kit.get(LOWHIT)[0][: 4 * SR], 420)
            h = kit.notes["hit"] * .22 * c["pulse"][1]
            i = int(t0 * SR)
            h = h[: n - i]
            wet[i:i + len(h)] += h
        k += 1
    p0, p1 = c["pulse"]
    if p1:
        p = pulse(sec, c["bpm"], 38)
        out[: len(p)] += p * np.linspace(p0, p1, len(p)) * .17
    b = bed(kit, c["bed"][0], sec + 1.5, seed=seed) * c["bed"][1]
    e = np.minimum(1, np.arange(len(b)) / (1.2 * SR)) * np.minimum(1, (len(b) - np.arange(len(b))) / (1.4 * SR))
    out[: len(b)] += b * e
    return out + room(wet, mix=.55)


def build(scenes):
    kit = Kit()
    total = sum(s for _, s in scenes)
    out = np.zeros(int((total + 4) * SR), np.float32)
    pos = 0.0
    for k, (mood, sec) in enumerate(scenes):
        if mood:
            a = scene(kit, mood, sec, k)
            a = a / (np.sqrt(np.mean(a[: int(sec * SR)] ** 2)) + 1e-9) * .1 * (1.12 if mood == "voyage2" else 1)
            i = int(pos * SR)
            a = a[: len(out) - i]
            out[i:i + len(a)] += a
        pos += sec
    return out[: int(total * SR)]


if __name__ == "__main__":
    import sys
    import audio
    audio.write_wav(sys.argv[1], build([(m, 14) for m in MOODS]) * 1.6)
    kit = Kit()
    for rid in (PIANO, PLUCK, LOWHIT):
        print(rid, round(kit.get(rid)[1], 2))
