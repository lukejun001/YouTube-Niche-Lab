"""Does the narration breathe like the reference channel's? Runs with every mix and writes out/pacing.md.

    python assets/_kit/pacing.py assets/micro-history        # again, from the saved voice layer

The ranges were measured on five Fern videos (../_research/fern-pacing.md). "Moments" are compared with Fern's most
picture-led three minutes of each video, because a short film is all story: no sponsor, few explanations."""
import json
import sys
from pathlib import Path

import numpy as np

SR = 44100
# name, low, high, what to do when it is outside
RANGES = [("words in one breath (middle)", 8, 14, "join short sentences; take commas out of the spoken text"),
          ("words in one breath (longest tenth)", 15, 26, "let some sentences run long"),
          ("pause after a sentence (middle), s", .29, .61, "lower or raise \"pause\""),
          ("shortest tenth of those pauses, s", .05, .28, "let some sentences run on (pause .2)"),
          ("longest tenth of those pauses, s", .66, 6, "give the important lines room"),
          ("medium pauses (0.5-1 s) a minute", 1.5, 6.5, "either run on or make it a real moment"),
          ("syllables a second", 4.6, 5.4, "set \"speed\""),
          ("moments without a voice in 3 minutes", 4, 14, "add \"hold\" to lines the picture can answer"),
          ("share of the film in moments, %", 5, 21, "fewer or shorter holds"),
          ("longest moment, s", 2.4, 6.2, "one long one, after the opening question"),
          ("longest stretch of talk, s", 15, 60, "put a moment in it")]


def syllables(w):
    import re
    import align
    n = 0
    for t in align.norm(w):
        k = len(re.findall(r"[aeiouy]+", t))
        n += max(1, k - (1 if t.endswith("e") and not t.endswith("le") and k > 1 else 0))
    return n or 1


def silences(voice, least=.12):
    """[(start, end)] where the voice layer is quiet, in seconds."""
    k = int(.01 * SR)
    e = np.sqrt((voice[: len(voice) // k * k].reshape(-1, k) ** 2).mean(1))
    loud = np.concatenate([e > np.percentile(e, 95) * .04, [True]])
    out, run = [], None
    for i, x in enumerate(loud):
        if not x and run is None:
            run = i
        if x and run is not None:
            if (i - run) * .01 >= least:
                out.append((run * .01, i * .01))
            run = None
    return out


def measure(voice, words, total):
    """words: [{"w", "start", "end"}] in film time, with the script's punctuation."""
    gaps = [(a, min(b, total)) for a, b in silences(voice[: int(total * SR)])]
    mid = np.array([(a["end"] + b["start"]) / 2 for a, b in zip(words, words[1:])])
    ln = np.zeros(len(mid))
    for a, b in gaps:                                         # each silence belongs to the word boundary nearest to it
        if a < words[0]["start"] or b > words[-1]["end"] + .3:
            continue
        i = int(np.argmin([0 if a - .1 <= m <= b + .1 else min(abs(m - a), abs(m - b)) for m in mid]))
        ln[i] = max(ln[i], b - a)
    end = np.array([w["w"].rstrip("'\"\u201d)").endswith((".", "!", "?", ":")) for w in words[:-1]])
    phr, cur, rate = [], [words[0]], []
    for w, g in zip(words[1:], ln):
        if g >= .2:
            phr.append((cur, g))
            cur = []
        cur.append(w)
    phr.append((cur, 0))
    talk = sum(p[-1]["end"] - p[0]["start"] for p, _ in phr)
    rate = [sum(syllables(w["w"]) for w in p) / (p[-1]["end"] - p[0]["start"] + .08) for p, _ in phr if len(p) >= 3]
    n = [len(p) for p, _ in phr]
    mom = [b - a for a, b in gaps if b - a >= 1.2]
    edges = [0] + [x for a, b in gaps if b - a >= 1.0 for x in (a, b)] + [total]
    s = ln[end]
    sent = s[s < 1.2] if (s < 1.2).any() else s
    val = [np.median(n), np.quantile(n, .9), np.median(sent), np.quantile(sent, .1), np.quantile(s, .9),
           ((ln >= .5) & (ln < 1)).sum() / total * 60, np.median(rate), len(mom) / total * 180, 100 * sum(mom) / total, max(mom, default=0),
           max(b - a for a, b in zip(edges[::2], edges[1::2]))]
    return [(name, round(float(v), 2), lo, hi, tip) for (name, lo, hi, tip), v in zip(RANGES, val)], talk


def report(ep, tl, voice, total, out):
    words = [{**w, "start": w["start"] + it["start"], "end": w["end"] + it["start"]} for it, sc in zip(tl, ep["scenes"]) for w in sc.get("_words") or []]
    if len(words) < 20:
        return
    rows, _ = measure(voice, words, total)
    bad = [r for r in rows if not r[2] <= r[1] <= r[3]]
    txt = ["# Pacing check", "", "This film against five Fern videos (ranges from `_research/fern-pacing.md`).", "", "| | This film | Fern | |", "|---|---|---|---|"]
    txt += [f"| {n} | {v:g} | {lo:g} to {hi:g} | {'ok' if lo <= v <= hi else tip} |" for n, v, lo, hi, tip in rows]
    (out / "pacing.md").write_text("\n".join(txt) + "\n", encoding="utf-8")
    (out / "words.json").write_text(json.dumps(words), encoding="utf-8")
    print(f"- pacing: {len(rows) - len(bad)} of {len(rows)} inside Fern's range (out/pacing.md)" + "".join(f"\n  {n}: {v:g}, Fern {lo:g} to {hi:g} -> {tip}" for n, v, lo, hi, tip in bad))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    o = Path(sys.argv[1]) / "out"
    total_ = json.loads((o / "timeline.json").read_text(encoding="utf-8"))["total"]
    for r in measure(np.load(o / "stems.npz")["voice"], json.loads((o / "words.json").read_text(encoding="utf-8")), total_)[0]:
        print(f"{r[0]:42} {r[1]:7g}   Fern {r[2]:g} to {r[3]:g}   {'ok' if r[2] <= r[1] <= r[3] else r[4]}")
