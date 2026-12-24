"""Is a recording clean? Word checks cannot tell: a line with a hum under it or its first sound chopped off is still understood.

    python assets/_kit/clean.py <voice.wav> ...

raw(a): faults in one take as the voice engine made it (starts at full level, ends at full level, sound that never falls quiet, a steady tone).
gaps(a): how quiet a finished recording gets in the short dips between words (dB under the voice). A clean voice falls far
down there; a hum or buzz fills the dips."""
import sys

import numpy as np

from audio import SR


def _db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-7)


def _voice(a):
    on = np.abs(a) > .01
    return _db(a[on]) if on.any() else -140.


def tones(a, n=4096, hop=512):
    """[(Hz, dB under the voice)] of lines in the spectrum that keep their level through the whole recording; speech moves."""
    if len(a) < 4 * n:
        return []
    w = np.hanning(n)
    F = np.array([np.abs(np.fft.rfft(a[i:i + n] * w)) for i in range(0, len(a) - n, hop)]) * 2 / w.sum()
    db, f, v, out = 20 * np.log10(np.percentile(F, 15, 0) + 1e-9), np.fft.rfftfreq(n, 1 / SR), _voice(a), []
    for i in range(14, len(f) - 12):                         # from 150 Hz: below that is the pitch of a low voice
        if f[i] > 9000:
            break
        around = np.median(np.r_[db[max(0, i - 12):i - 3], db[i + 4:i + 13]])
        if db[i] == db[i - 3:i + 4].max() and db[i] - around > 8 and db[i] - v > -60:
            out.append((round(float(f[i])), round(float(db[i] - v))))
    return sorted(out, key=lambda x: -x[1])


def raw(a):
    """Faults of one take, in words; [] when it is clean."""
    v, n, out = _voice(a), int(.012 * SR), []
    if _db(a[:n]) - v > -35:
        out.append(f"starts at {_db(a[:n]) - v:.0f} dB")
    if _db(a[-n:]) - v > -30:
        out.append(f"ends at {_db(a[-n:]) - v:.0f} dB")
    m = int(.02 * SR)
    e = [_db(a[i:i + m]) for i in range(0, len(a) - m, m)]
    if np.percentile(e, 5) - v > -45:
        out.append(f"never quieter than {np.percentile(e, 5) - v:.0f} dB")
    out += [f"tone {f} Hz at {d} dB" for f, d in tones(a) if d > -30]
    return out


def gaps(a, longest=.6):
    """Median and worst tenth (dB under the voice) of the quietest 10 ms in every half second that has speech on both sides."""
    m, v = int(.01 * SR), _voice(a)
    e = np.array([_db(a[i:i + m]) for i in range(0, len(a) - m, m)]) - v
    talk, r, out = e > -14, int(longest / .01), []
    for i in range(0, len(e) - 50, 25):
        k = i + int(e[i:i + 50].argmin())
        if talk[max(0, k - r // 2):k].any() and talk[k:k + r // 2].any():
            out.append(e[k])
    return [round(float(np.percentile(out, q))) for q in (50, 90)] if out else None


if __name__ == "__main__":
    import audio
    for p in sys.argv[1:]:
        a = audio.read_wav(p)
        print(f"{p}: dips between words {gaps(a)} dB (middle, worst tenth)")
