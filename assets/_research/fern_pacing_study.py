"""When does a narrator talk, when do they stop, and what do the pictures and the sound do meanwhile?

    python assets/_research/fern_pacing_study.py listen  03PJMQ5b2PE ...      # words + speech detector (slow, kept)
    python assets/_research/fern_pacing_study.py measure 03PJMQ5b2PE ...      # pauses, picture-led moments, delivery
    python assets/_research/fern_pacing_study.py sheet   03PJMQ5b2PE --out DIR   # stills of each moment without a voice
    A film of our own:  measure name=path/to/film.mp4

A pause is the stretch between two words where the Silero speech detector hears no voice (music may play). Word times
alone are not enough: the speech model ends a word up to 0.2 s early. Kept YouTube captions give the words when there are any. `check` compares both with a voice track that is
known (stems.npz of a kit film), which is how the numbers were validated.
Only totals go into fern-pacing.json. Word lists, moments and stills stay in library/<id>/ (git-ignored).
"""
import argparse
import glob
import json
import os
import re
import statistics as st
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "_kit"), str(HERE.parents[1])]
import align  # noqa: E402

LIB, OUT, SR, HOP = HERE / "library", HERE / "fern-pacing.json", 16000, 512
BEAT = 1.0          # from here on a pause is a moment of its own, not a breath


def where(v):
    if "=" in v:
        name, path = v.split("=", 1)
        return name, Path(path), LIB / f"_{name}"
    return v, LIB / v / "media.mp4", LIB / v


def pcm(folder):
    f = wave.open(str(folder / "speech.wav"))
    return np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768


def vad(a):
    import onnxruntime as ort
    p = glob.glob(os.path.expanduser("~/.cache/huggingface/hub/models--istupakov--silero-vad-onnx/snapshots/*/**/*.onnx"), recursive=True)[0]
    o = ort.SessionOptions()
    o.intra_op_num_threads = 1
    s = ort.InferenceSession(p, o, providers=["CPUExecutionProvider"])
    state, ctx, out = np.zeros((2, 1, 128), np.float32), np.zeros(64, np.float32), []
    for i in range(0, len(a) - HOP, HOP):
        r, state = s.run(None, {"input": np.concatenate([ctx, a[i:i + HOP]])[None], "state": state, "sr": np.array(SR, np.int64)})
        ctx = a[i + HOP - 64:i + HOP]
        out.append(float(r[0][0]))
    return np.array(out, np.float32)


def caption_words(vtt):
    """Words, start times and punctuation from YouTube's own captions (each word there has its own time)."""
    sec = lambda h, m, s: int(h) * 3600 + int(m) * 60 + float(s)  # noqa: E731
    out, t0 = [], 0.0
    for line in vtt.read_text(encoding="utf-8").splitlines():
        m = re.match(r"(\d+):(\d+):([\d.]+) -->", line)
        if m:
            t0 = sec(*m.groups())
        if "<c>" in line:
            first = re.match(r"([^<]+)", line)
            got = ([(t0, first[1])] if first else []) + [(sec(*x[:3]), x[3]) for x in re.findall(r"<(\d+):(\d+):([\d.]+)><c>([^<]*)</c>", line)]
            out += [(t, w.replace("&gt;", "").strip()) for t, w in got]
    out = [(t, w) for t, w in out if w and not w.startswith("[")]
    return [{"w": w, "start": t, "end": min(t + .09 * len(w) + .1, n), "vtt": 1} for (t, w), (n, _) in zip(out, out[1:] + [(1e9, "")])]


def listen(v):
    name, media, d = where(v)
    d.mkdir(parents=True, exist_ok=True)
    wav = d / "speech.wav"
    if not wav.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(media), "-vn", "-ac", "1", "-ar", str(SR), str(wav)], check=True)
    vtt = next(d.glob("*.vtt"), None)
    w = caption_words(vtt) if vtt else align.words(wav)
    if not (d / "vad.npy").exists():
        np.save(d / "vad.npy", vad(pcm(d)))
    return w, np.load(d / "vad.npy")


def pauses(words, p):
    """[(start, end)] per gap between neighbouring words, from the speech detector; (t, t) when they run together."""
    out, quiet = [], p < .35
    for a, b in zip(words, words[1:]):
        t0, t1 = a["start"] + .06, b["start"] + .10
        if a["start"] > b["start"] - .16:                 # no room for a pause
            out.append((b["start"], b["start"]))
            continue
        i, j = int(t0 * SR / HOP), max(int(t0 * SR / HOP) + 1, int(np.ceil(t1 * SR / HOP)))
        best, run = (0, 0), None
        for k in range(i, min(j, len(quiet)) + 1):
            on = k < min(j, len(quiet)) and quiet[k]
            if on and run is None:
                run = k
            if not on and run is not None:
                if k - run > best[1] - best[0]:
                    best = (run, k)
                run = None
        s, e = best[0] * HOP / SR, best[1] * HOP / SR
        g = b["start"] - a["end"]
        if g > 2 and e - s < g * .6 and "vtt" not in a:                      # the detector took a sound for a voice: believe the words
            s, e = a["end"], b["start"]
        out.append((s, e) if e - s >= .06 else (b["start"], b["start"]))
    return out


def syllables(w):
    n = 0
    for t in align.norm(w):
        k = len(re.findall(r"[aeiouy]+", t))
        n += max(1, k - (1 if t.endswith("e") and not t.endswith("le") and k > 1 else 0))
    return n or 1


def q(xs, *ps):
    return [round(float(np.quantile(xs, x)), 2) for x in ps] if len(xs) else None


def motion_of(media, d):
    """Mean picture change per 0.2 s (160x90 grey) and the cuts."""
    side = d / "picture.npz"
    if side.exists():
        z = np.load(side)
        return z["diff"], z["cuts"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(media), "-vf", "fps=5,scale=160:90,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 90, 160).astype(np.float32)
    diff = np.concatenate([[0], np.abs(np.diff(f, axis=0)).mean((1, 2))])
    from fern_deep_study import find_cuts
    cuts = np.array(find_cuts(media))
    np.savez(side, diff=diff, cuts=cuts)
    return diff, cuts


def measure(v):
    name, media, d = where(v)
    words, p = listen(v)
    a = pcm(d)
    dur = len(a) / SR
    diff, cuts = motion_of(media, d)
    gaps = pauses(words, p)
    ln = np.array([e - s for s, e in gaps])
    end = np.array([bool(re.search(r"[.!?][\"')]*$", w["w"])) for w in words[:-1]])
    com = np.array([bool(re.search(r"[,;:\u2014-]$", w["w"])) for w in words[:-1]])

    k = int(.05 * SR)
    rms = 20 * np.log10(np.sqrt((a[: len(a) // k * k].reshape(-1, k) ** 2).mean(1)) + 1e-6)
    lev = lambda t0, t1: float(np.median(rms[int(t0 / .05):max(int(t0 / .05) + 1, int(t1 / .05))]))  # noqa: E731

    # moments: every stretch of a second or more without a voice, with the opening and the end of the film
    spans = [(0.0, words[0]["start"], -1)] + [(s, e, i) for i, (s, e) in enumerate(gaps)] + [(words[-1]["end"], dur, len(words) - 1)]
    moments = []
    for s, e, i in spans:
        if e - s < BEAT:
            continue
        inner = [float(c) for c in cuts if s - .05 <= c <= e + .05]
        voice, bed = lev(max(0, s - 4), s) if s > 1 else None, lev(s + .15, e - .1)
        thirds = [lev(s + .15 + (e - s - .25) * x / 3, s + .15 + (e - s - .25) * (x + 1) / 3) for x in range(3)]
        moments.append(dict(start=round(s, 2), len=round(e - s, 2), after=" ".join(w["w"] for w in words[max(0, i - 7):i + 1]),
                            before=" ".join(w["w"] for w in words[i + 1:i + 9]), sentence_end=bool(i < 0 or i >= len(end) or end[i]),
                            cuts=[round(c - s, 2) for c in inner], motion=round(float(diff[int(s * 5):int(e * 5) + 1].mean()), 2),
                            bed_under_voice=None if voice is None else round(bed - voice, 1), swell=round(thirds[-1] - thirds[0], 1),
                            peak_vs_voice=None if voice is None else round(float(rms[int(s / .05):int(e / .05) + 1].max()) - voice, 1)))

    # phrases: words between pauses of 0.2 s or more
    phr, cur = [], [0]
    for i, g in enumerate(ln, 1):
        if g >= .2:
            phr.append(cur)
            cur = []
        cur.append(i)
    phr.append(cur)
    rate, n_w, t_w = [], [], []
    for c in phr:
        t0 = words[c[0]]["start"]
        t1 = gaps[c[-1]][0] if c[-1] < len(gaps) and ln[c[-1]] >= .2 else words[c[-1]]["end"]
        n_w.append(len(c))
        t_w.append(t1 - t0)
        if len(c) >= 3 and t1 - t0 > .5:
            rate.append(sum(syllables(words[i]["w"]) for i in c) / (t1 - t0))
    # talk between two moments
    talk, t0, n0 = [], None, 0
    marks = [i for i, g in enumerate(ln) if g >= BEAT]
    for i0, i1 in zip([-1] + marks, marks + [len(words) - 1]):
        talk.append((gaps[i1][0] if i1 < len(gaps) else words[-1]["end"]) - words[i0 + 1]["start"])
    talking = float(sum(t_w))
    lens = np.array([m["len"] for m in moments if 0 < m["start"] < dur - m["len"] - 1])
    res = dict(length=round(dur, 1), words=len(words), wpm_overall=round(len(words) / dur * 60), wpm_while_talking=round(len(words) / talking * 60),
               voice_share=round(talking / dur, 3),
               sentence_pause=dict(zip(("p10", "p25", "median", "p75", "p90"), q(ln[end], .1, .25, .5, .75, .9))),
               sentence_run_on=round(float((ln[end] < .2).mean()), 2),
               comma_pause=q(ln[com], .25, .5, .75), comma_no_pause=round(float((ln[com] < .1).mean()), 2),
               pause_without_punctuation_per_min=round(float(((ln >= .2) & ~end & ~com).sum()) / dur * 60, 2),
               pauses_by_length={n: round(float(((ln >= lo) & (ln < hi)).sum()) / dur * 60, 2) for n, lo, hi in
                                 (("0.2-0.5", .2, .5), ("0.5-1", .5, 1), ("1-2", 1, 2), ("2-4", 2, 4), ("4+", 4, 999))},
               moments=len(lens), moments_per_min=round(len(lens) / dur * 60, 2), moment_len=q(lens, .25, .5, .75, .9), moment_longest=round(float(lens.max()), 1) if len(lens) else 0,
               time_in_moments=round(float(lens.sum()) / dur, 3), first_word_at=words[0]["start"],
               moments_after_sentence=round(st.mean([m["sentence_end"] for m in moments]), 2) if moments else None,
               cuts_in_moment=q([len(m["cuts"]) for m in moments], .25, .5, .75), cut_near_moment_start=round(st.mean([any(c < .6 for c in m["cuts"]) for m in moments]), 2) if moments else None,
               bed_under_voice=q([m["bed_under_voice"] for m in moments if m["bed_under_voice"] is not None], .25, .5, .75),
               peak_vs_voice=q([m["peak_vs_voice"] for m in moments if m["peak_vs_voice"] is not None], .25, .5, .75),
               talk_between_moments=q(talk, .25, .5, .75, .9), phrase_words=q(n_w, .25, .5, .75, .9), phrase_seconds=q(t_w, .25, .5, .75, .9),
               syllables_per_s=q(rate, .1, .25, .5, .75, .9), rate_spread=round(float(np.std(rate) / np.mean(rate)), 3))
    (d / "moments.json").write_text(json.dumps(moments, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(d / "gaps.npy", np.array(gaps))
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    data[name] = res
    OUT.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return res


def sheet(v, out, least=1.2, per=10):
    """Rows of six stills, one row per moment, with the words before and after."""
    from PIL import Image, ImageDraw, ImageFont
    name, media, d = where(v)
    ms = [m for m in json.loads((d / "moments.json").read_text(encoding="utf-8")) if m["len"] >= least]
    f = ImageFont.truetype("arial.ttf", 15)
    out.mkdir(parents=True, exist_ok=True)
    for page in range(0, len(ms), per):
        rows = []
        for m in ms[page:page + per]:
            row = Image.new("RGB", (6 * 250, 150), (16, 16, 16))
            for k in range(6):
                t = max(0, m["start"] - .3) + (m["len"] + .5) * k / 5
                raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(media), "-frames:v", "1", "-vf", "scale=250:125", "-f", "rawvideo",
                                      "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
                if len(raw) == 250 * 125 * 3:
                    row.paste(Image.frombytes("RGB", (250, 125), raw), (k * 250, 0))
            ImageDraw.Draw(row).text((4, 128), f"{int(m['start'] // 60)}:{m['start'] % 60:04.1f}  {m['len']:.1f}s  bed {m['bed_under_voice']} peak {m['peak_vs_voice']} cuts {m['cuts']}  "
                                               f"\u2026{m['after'][-60:]}  ||  {m['before'][:50]}", fill=(255, 230, 120), font=f)
            rows.append(row)
        im = Image.new("RGB", (1500, 150 * len(rows)))
        for k, r in enumerate(rows):
            im.paste(r, (0, 150 * k))
        im.save(out / f"{name}-{page // per:02d}.jpg", quality=80)
    print(name, len(ms), "moments")


def check(film, stems):
    """How well pauses are found under music: a kit film against its own voice layer."""
    words, p = listen(film)
    z = np.load(stems)["voice"]
    k = int(.01 * 44100)
    e = np.sqrt((z[: len(z) // k * k].reshape(-1, k) ** 2).mean(1))
    loud = e > np.percentile(e, 95) * .04
    true, run = [], None
    for i, x in enumerate(loud):
        if not x and run is None:
            run = i
        if x and run is not None:
            if i - run >= 20:
                true.append((run * .01, i * .01))
            run = None
    got = [g for g in pauses(words, p) if g[1] - g[0] >= .2]
    err = []
    for s, e_ in true[1:]:
        m = max(got, key=lambda g: min(g[1], e_) - max(g[0], s), default=None)
        if m and min(m[1], e_) - max(m[0], s) > 0:
            err.append((m[1] - m[0]) - (e_ - s))
    print(f"true pauses >= 0.2 s: {len(true) - 1}, found {len(err)}, found but not there {len(got) - len(err)}; "
          f"length error median {np.median(err):+.2f} s, 80% within {np.quantile(np.abs(err), .8):.2f} s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("listen", "measure", "sheet", "check"))
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--least", type=float, default=1.2)
    a = ap.parse_args()
    if a.cmd == "check":
        return check(*a.videos)
    for v in a.videos:
        if a.cmd == "listen":
            print(v, len(listen(v)[0]), "words", flush=True)
        elif a.cmd == "measure":
            print(v, json.dumps(measure(v)), flush=True)
        else:
            sheet(v, a.out, a.least)


if __name__ == "__main__":
    main()
