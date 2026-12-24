"""Calm the melody of a reading. Our engine reads like a storyteller: the pitch moves about 11 semitones (9 in 10 moments), a dry
documentary narrator about 5 to 6. flatten() pulls the pitch towards the middle of each phrase; speed, timing and the sound of
the vowels stay as they are (pitch-synchronous overlap-add: the same little waves, set closer together or further apart)."""
import numpy as np

from audio import SR

HOP = int(.005 * SR)


def contour(a, lo=65, hi=260):
    """Pitch every 5 ms (Hz, 0 where there is no clear voice), free of octave slips."""
    n, q0, q1 = int(.046 * SR), SR // hi, SR // lo
    x = np.pad(a, n // 2)
    k = len(a) // HOP
    C = np.zeros((k, q1 - q0), np.float32)
    w = np.hanning(n)
    rw = np.fft.irfft(np.abs(np.fft.rfft(w, 2 * n)) ** 2)[:n]
    gate = np.percentile(np.abs(a), 90) * .12
    loud = np.zeros(k, bool)
    for i in range(k):
        s = x[i * HOP:i * HOP + n]
        s = s - s.mean()
        if np.sqrt((s ** 2).mean()) < gate:
            continue
        r = np.fft.irfft(np.abs(np.fft.rfft(s * w, 2 * n)) ** 2)[:n] / rw
        loud[i] = True
        C[i] = r[q0:q1] / (r[0] + 1e-12)
    # the smoothest path through the good candidates
    lag = np.log2(np.arange(q0, q1))
    f, i = np.zeros(k), 0
    while i < k:
        if not loud[i]:
            i += 1
            continue
        j = i
        while j < k and loud[j]:
            j += 1
        c = C[i:j][:, ::2] - .12 * (lag[::2] - lag[0])            # a slight preference for the shorter period: no octave down
        g = lag[::2]
        step = 6. * np.abs(g[:, None] - g[None, :])
        cost, back = c[0].copy(), np.zeros((j - i, len(g)), int)
        for t in range(1, j - i):
            m = cost[:, None] - step
            back[t] = m.argmax(0)
            cost = m.max(0) + c[t]
        b = int(cost.argmax())
        for t in range(j - i - 1, -1, -1):
            if C[i + t][b * 2] > .45:
                f[i + t] = SR / (q0 + b * 2)
            b = back[t][b]
        i = j
    v = f > 0                                                     # single voiced or unvoiced frames are mistakes
    for i in range(2, k - 2):
        if v[i] != v[i - 1] and v[i - 1] == v[i + 1]:
            f[i] = (f[i - 1] + f[i + 1]) / 2 if v[i - 1] else 0
    return f


def _runs(v):
    d = np.diff(np.concatenate([[0], v.astype(int), [0]]))
    return zip(np.where(d == 1)[0], np.where(d == -1)[0])


def _marks(a, f, i0, i1):
    """One mark per wave of the voice between two frames, each on the wave's main peak."""
    s, e = i0 * HOP, min(len(a) - 1, i1 * HOP)
    per = lambda p: SR / f[min(max(int(p // HOP), i0), i1 - 1)]  # noqa: E731
    seg = a[s:e]
    sign = 1 if np.percentile(seg, 99.5) > -np.percentile(seg, .5) else -1
    y = np.convolve(a * sign, np.hanning(41) / np.hanning(41).sum(), "same")
    mid = s + int(np.argmax(y[s:e]))
    out = [mid]
    for way in (1, -1):
        p = mid
        while True:
            t = per(p)
            q0, q1 = p + way * t * .8, p + way * t * 1.2
            x0, x1 = int(min(q0, q1)), int(max(q0, q1)) + 1
            if x0 < s or x1 > e:
                break
            near = np.arange(x0, x1)
            p = x0 + int(np.argmax(y[x0:x1] * (1 - .5 * np.abs(near - (p + way * t)) / t)))
            out.append(p)
    return np.array(sorted(out))


def flatten(a, keep=.55, phrase=.25):
    """keep: how much of the pitch movement stays (1 = all). A phrase ends where the voice is silent for `phrase` seconds."""
    f = contour(a)
    v = f > 0
    if v.sum() < 20:
        return a
    every = np.median(np.log(f[v]))
    goal, gap, start, last = f.copy(), int(phrase * SR / HOP), None, None
    groups = []
    for i, j in _runs(v):
        if start is None or i - last > gap:
            groups.append([])
            start = i
        groups[-1].append((i, j))
        last = j
    for g in groups:
        idx = np.concatenate([np.arange(i, j) for i, j in g])
        mid = .5 * np.median(np.log(f[idx])) + .5 * every          # phrases also come a little closer to each other
        goal[idx] = np.exp(mid + keep * (np.log(f[idx]) - mid))
    out = a.astype(np.float64).copy()
    for i, j in _runs(v):
        if j - i < 6:
            continue
        m = _marks(a, f, i, j)
        if len(m) < 4:
            continue
        s, e = m[0], m[-1]
        new, norm = np.zeros(e - s + 1), np.zeros(e - s + 1)
        p = float(s)
        while p <= e:
            c = int(np.abs(m - p).argmin())
            left = m[c] - m[c - 1] if c else m[1] - m[0]
            right = m[c + 1] - m[c] if c + 1 < len(m) else m[-1] - m[-2]
            w = np.concatenate([.5 - .5 * np.cos(np.pi * np.arange(left) / left), .5 + .5 * np.cos(np.pi * np.arange(right) / right)])
            src = np.arange(m[c] - left, m[c] + right)
            ok = (src >= 0) & (src < len(a))
            dst = src - m[c] + int(round(p)) - s
            ok &= (dst >= 0) & (dst < len(new))
            new[dst[ok]] += a[src[ok]] * w[ok]
            norm[dst[ok]] += w[ok]
            q = min(max(int(p // HOP), i), j - 1)                   # the voice's own uneven waves, each a little longer or shorter
            p += (right if p >= m[c] or not c else left) * f[q] / goal[q]
        new /= np.maximum(norm, .35)
        n = min(len(new) // 3, m[1] - m[0])                        # over the first and last wave: from the original and back
        r = np.linspace(0, 1, n)
        new[:n] = new[:n] * r + a[s:s + n] * (1 - r)
        new[-n:] = new[-n:] * r[::-1] + a[e + 1 - n:e + 1] * (1 - r[::-1])
        k = np.sqrt(np.mean(a[s:e + 1] ** 2) / (np.mean(new ** 2) + 1e-12))
        out[s:e + 1] = new * (1 + (k - 1) * np.minimum(1, np.minimum(np.arange(len(new)), np.arange(len(new))[::-1]) / max(1, n)))
    return out.astype(np.float32)
