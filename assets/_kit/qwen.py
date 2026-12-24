"""Narration with Qwen3-TTS 1.7B CustomVoice (Apache 2.0) through speech.cpp (MIT), local, on the graphics chip.

A whole scene is spoken in ONE take, so the melody runs on from sentence to sentence. Several takes are made,
each is read back by the speech model (align.py), and the one that says every word with the most life in it wins.
Only then are the pauses between sentences stretched to what the script asks; words are never cut or moved.

    voice = dict(engine="qwen", name="ryan", instructions="...", seeds=[11, 23, 37], temperature=.9, speed=1.0)
    a scene may override with  "voice": {"seeds": [...], "instructions": "..."}
    "syllables": 4.9 with "pace" / "within" on lines reads some of them faster or slower (pace.py)

Files (git-ignored): .speech/bin/speech.exe, .speech/models/*.gguf. See README.md for the download commands.
"""
import difflib
import hashlib
import json
import os
import re
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np

import align
import audio
import pace
from audio import SR

KIT = Path(__file__).resolve().parent
EXE = KIT / ".speech" / "bin" / ("speech.exe" if os.name == "nt" else "speech")
MODEL = KIT / ".speech" / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice-Q6_K.gguf"


def available():
    return EXE.exists() and MODEL.exists()


class Server:
    """The engine, loaded once and listening on this computer only; stopped again when the block ends."""

    def __enter__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.p = subprocess.Popen([str(EXE), "serve", str(MODEL), "--host", "127.0.0.1", "--port", str(self.port), "--language", "en"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(300):
            if self.p.poll() is not None:
                raise RuntimeError("the voice engine stopped while loading")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2).read()
                return self
            except OSError:
                time.sleep(1)
        self.__exit__()
        raise RuntimeError("the voice engine did not start")

    def __exit__(self, *_):
        self.p.terminate()
        self.p.wait(20)

    def say(self, job, out):
        body = {"input": job["text"], "voice": job["voice"], "instructions": job["instructions"], "seed": job["seed"],
                "temperature": job["temperature"], "language": "en", "response_format": "wav"}
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/audio/speech", json.dumps(body).encode(), {"Content-Type": "application/json"})
        data = urllib.request.urlopen(r, timeout=1200).read()
        Path(out).write_bytes(data)


def _norm(s):
    return re.sub(r"[^a-z0-9 ]", "", s.lower().replace("-", " ")).split()


def melody(a):
    """How much the pitch moves, in semitones (a flat reader is under 2, a lively one over 3)."""
    pit, gate = [], np.percentile(np.abs(a), 90) * .25
    for i in range(0, len(a) - 1764, 1764):
        x = a[i:i + 1764] - a[i:i + 1764].mean()
        if np.sqrt((x ** 2).mean()) < gate:
            continue
        c = np.fft.irfft(np.abs(np.fft.rfft(x, 4096)) ** 2)[:1764]
        q = 147 + c[147:735].argmax()
        if c[q] > .55 * c[0]:
            pit.append(SR / q)
    if len(pit) < 8:
        return 0.
    st = 12 * np.log2(np.array(pit) / np.median(pit))
    return float(st[abs(st) < 9].std())


def judge(wav, text):
    """How clean a take is: script words heard, words added (a stutter), pauses where the script has no punctuation."""
    heard = align.words(wav)
    timed = align.align(text, heard)
    share = sum(w["matched"] for w in timed) / max(1, len(timed))
    have, want = [t for w in heard for t in align.norm(w["w"])], [t for w in text.split() for t in align.norm(w)]
    extra = sum(b1 - b0 for op, _, _, b0, b1 in difflib.SequenceMatcher(None, want, have, autojunk=False).get_opcodes() if op == "insert")
    script = text.split()
    odd = [f"{script[i]}|{script[i + 1]}" for i in range(len(script) - 1)
           if script[i][-1].isalnum() and timed[i]["matched"] and timed[i + 1]["matched"] and timed[i + 1]["start"] - timed[i]["end"] > .3]
    mel = melody(audio.read_wav(wav))
    return {"share": share, "extra": extra, "odd": odd, "melody": mel, "timed": timed, "heard": heard,
            "score": share - .04 * extra - .04 * len(odd) + .01 * min(mel, 4.5)}


def _gap(a, t0, t1):
    """The quietest moment between two sentences, as a sample index."""
    i, j = int(max(0, t0 - .05) * SR), int(min(len(a) / SR, t1 + .12) * SR)
    n = int(.03 * SR)
    if j - i <= n:
        return (i + j) // 2
    e = np.convolve(a[i:j] ** 2, np.ones(n) / n, "valid")
    return i + int(e.argmin()) + n // 2


def _quiet(a, i):
    """The silence around sample i: from where the last word has died away to where the next one starts."""
    h = int(.005 * SR)
    ref = np.percentile(np.abs(a[np.abs(a) > .003]), 90) if np.any(np.abs(a) > .003) else 1
    e = lambda k: np.sqrt(np.mean(a[k:k + 2 * h] ** 2)) if 0 <= k < len(a) - 2 * h else 1e9     # noqa: E731
    lo = hi = i
    while lo - h > 0 and e(lo - h) < ref * .035:
        lo -= h
    while hi + h < len(a) and e(hi) < ref * .035:
        hi += h
    return lo, max(hi, lo)


def wait(ln):
    """Seconds of silence after a line: its pause, or the length of the moment the pictures get."""
    return float(ln["hold"]["len"]) if ln.get("hold") else float(ln.get("pause", .35))


def run_on(a, lines, timed):
    """Shorten the breaths inside each line, so that sentences run the way a good narrator's do. Only silence is taken out.
    A comma keeps up to "breath" seconds (.16 unless the line says otherwise), a place without one .08, a full stop .42;
    after 14 words without a rest one comma keeps .3, so that long sentences still breathe."""
    ed, out, begin, gone, new, k = int(.01 * SR), [], 0, 0, [dict(w) for w in timed], 0
    ramp = np.linspace(0, 1, ed, dtype=np.float32)
    for ln in lines:
        words, run = ln["say"].split(), 0
        for i in range(k, k + len(words)):
            new[i]["start"], new[i]["end"] = timed[i]["start"] - gone / SR, timed[i]["end"] - gone / SR
            run += 1
            if i == k + len(words) - 1:
                break
            w = words[i - k]
            lo, hi = _quiet(a, _gap(a, timed[i]["end"], timed[i + 1]["start"]))
            comma, stop = w[-1] in ",;:", w[-1] in ".!?"
            cap = .42 if stop else ln.get("breath", .16) if comma else .08
            if comma and run >= 14 and k + len(words) - i > 5:
                cap = max(cap, .3)
            keep = int(max(cap, .03) * SR / 2)
            if hi - lo >= .18 * SR:
                if min(cap, (hi - lo) / SR) >= .2:
                    run = 0
                if hi - lo > 2 * keep + ed and lo + keep - begin > 2 * ed:      # (two gaps can share one silence)
                    seg = a[begin:lo + keep].copy()
                    if out:
                        seg[:ed] *= ramp
                    seg[-ed:] *= ramp[::-1]
                    out.append(seg)
                    begin, gone = hi - keep, gone + hi - lo - 2 * keep
        k += len(words)
    seg = a[begin:].copy()
    if out:
        seg[:ed] *= ramp
    return np.concatenate(out + [seg]), new


JOIN = set("and but so or because which who that when where while if as than until before after".split())
BREATHS = (.62, .3, .44, .24, .36, .21, .52, .27)       # in-sentence pauses of a good narrator are uneven (fern-pacing.md)


def phrase(a, lines, timed, per100=2.2):
    """Uneven, meant pauses inside sentences instead of equal ones. The voice's own pauses say where; the longest of them
    become real breaths of very different lengths (about `per100` in 100 words), a few stay short, the rest close up.
    "..." in the spoken text is a hesitation before the words that follow and gets a pause of its own."""
    spots, k = [], 0
    for n, ln in enumerate(lines):
        words = ln["say"].split()
        for i in range(k, k + len(words) - 1):
            w, nxt = words[i - k], re.sub(r"\W", "", words[i - k + 1].lower())
            lo, hi = _quiet(a, _gap(a, timed[i]["end"], timed[i + 1]["start"]))
            raw = (hi - lo) / SR
            if raw < .05 or (spots and spots[-1]["hi"] > lo):
                continue
            kind = "beat" if w.endswith("...") else "stop" if w[-1] in ".!?" else "list" if "breath" in ln and w[-1] in ",;:" else "in"
            like = raw + (.12 if w[-1] in ",;:" else 0) + (.08 if nxt in JOIN else 0) - (.3 if min(i - k + 1, k + len(words) - 1 - i) < 3 else 0)
            spots.append(dict(i=i, line=n, lo=lo, hi=hi, raw=raw, kind=kind, like=like, ln=ln))
        k += len(words)
    inner = sorted((x for x in spots if x["kind"] == "in"), key=lambda x: -x["like"])
    fixed = [x["i"] for x in spots if x["kind"] != "in"]
    left, real = max(0, round(k * per100 / 100) - len(fixed)), []
    for x in inner:                                                # real breaths, at least five words from the next one
        if len(real) < left and x["raw"] >= .1 and x["like"] > .15 and all(abs(x["i"] - j) >= 5 for j in fixed + [y["i"] for y in real]):
            real.append(x)
    ends = [-1] + [sum(len(ln["say"].split()) for ln in lines[: n + 1]) - 1 for n in range(len(lines))]
    while True:                                                    # nobody says more than about 19 words without a breath
        at = sorted(set(fixed + [x["i"] for x in real] + [e for e, ln in zip(ends[1:], lines) if wait(ln) >= .2] + [-1, ends[-1]]))
        long = [(i, j) for i, j in zip(at, at[1:]) if j - i > 19]
        more = [max(c, key=lambda x: x["like"]) for i, j in long
                if (c := [x for x in inner if x not in real and x["raw"] >= .08 and i + 5 <= x["i"] <= j - 4])]
        if not more:
            break
        real += more
    seed = int(hashlib.sha1(" ".join(ln["say"] for ln in lines).encode()).hexdigest(), 16)
    for m, x in enumerate(sorted(real, key=lambda x: x["i"])):
        x["want"] = max(.2, min(BREATHS[(seed + m) % len(BREATHS)], x["raw"] * 1.6))
    for m, x in enumerate(y for y in inner if "want" not in y):    # the rest: some just audible, most of them closed
        x["want"] = min(x["raw"], (.15, .05, .11, .04, .07)[m % 5])
    for m, x in enumerate(x for x in spots if x["kind"] == "beat"):
        x["want"] = min((.34, .5, .17, .4)[(seed + m) % 4], x["raw"] * 1.6)
    for x in spots:
        if x["kind"] == "stop":
            x["want"] = float(np.clip(x["raw"], .25, .5))
        if x["kind"] == "list":
            x["want"] = float(x["ln"]["breath"])
    ed, out, begin, moved = int(.01 * SR), [], 0, []
    ramp = np.linspace(0, 1, ed, dtype=np.float32)
    for x in spots:
        n, want = x["hi"] - x["lo"], int(x["want"] * SR)
        if abs(want - n) < ed or x["lo"] - begin < 2 * ed:
            continue
        keep = min(want, n) // 2                                   # the voice's own silence on both sides, more or less of it between
        seg = a[begin:x["lo"] + keep].copy()
        if out:
            seg[:ed] *= ramp
        seg[-ed:] *= ramp[::-1]
        out += [seg, np.zeros(max(0, want - 2 * keep), np.float32)]
        begin = x["hi"] - keep
        moved.append(((x["lo"] + x["hi"]) / 2 / SR, (want - n) / SR))
    seg = a[begin:].copy()
    if out:
        seg[:ed] *= ramp
    shift = lambda t: t + sum(d for at, d in moved if at < t)      # noqa: E731
    return np.concatenate(out + [seg]), [{**w, "start": shift((w["start"] + w["end"]) / 2) + (w["start"] - w["end"]) / 2,
                                          "end": shift((w["start"] + w["end"]) / 2) + (w["end"] - w["start"]) / 2} for w in timed]


def fit_pauses(a, lines, timed):
    """Give every gap between sentences the silence the script asks for; only silence is added or taken out, never sound."""
    counts, cuts, k = [len(ln["say"].split()) for ln in lines], [], 0
    for n, ln in zip(counts[:-1], lines):
        k += n
        cuts.append((*_quiet(a, _gap(a, timed[k - 1]["end"], timed[k]["start"])), wait(ln)))
    ed = int(.012 * SR)
    ramp = np.linspace(0, 1, ed, dtype=np.float32)
    out, marks, pos, k, begin = [], [], 0, 0, 0
    for i, ln in enumerate(lines):
        lo, hi, want = cuts[i] if i < len(cuts) else (len(a), len(a), 0.)
        keep = min((hi - lo) // 2, int(want * SR / 2))                            # a little of the real room on both sides
        end = lo + keep if i < len(cuts) else len(a)
        seg = a[begin:end].copy()
        if i:
            seg[:ed] *= ramp
        if i < len(cuts):
            seg[-ed:] *= ramp[::-1]
        first, last = timed[k], timed[k + counts[i] - 1]
        off = pos - begin
        marks.append({"text": ln.get("text", ln["say"]), "start": round((cuts[i - 1][1] if i else first["start"] * SR) / SR + off / SR, 3),
                      "end": round((lo if i < len(cuts) else last["end"] * SR) / SR + off / SR, 3)})
        out.append((pos, seg))
        pos += len(seg)
        if i < len(cuts):
            pos += max(0, int(want * SR) - 2 * keep)
            begin = hi - keep
        k += counts[i]
    whole = audio.room_tone(pos)
    for at, seg in out:
        whole[at:at + len(seg)] += seg
    return whole, marks


def narrate(ep, vdir, targets, cfg):
    """Write one wav + sentence marks per scene in `targets` ({scene id: wav path}).

    The narrator speaks a whole scene in one take. A line with "by": "name" is a quotation, read by that entry of the
    episode's voice "speakers"; the narrator stops for it and goes on afterwards."""
    if not available():
        raise SystemExit("! the Qwen voice engine is not downloaded (see assets/_kit/README.md)")
    d, plan, todo = Path(vdir) / "takes", [], []
    d.mkdir(parents=True, exist_ok=True)
    for sc in ep["scenes"]:
        if sc["id"] not in targets or Path(targets[sc["id"]]).exists():
            continue
        parts = [(sc["id"], [i for i, ln in enumerate(sc["read"]) if not ln.get("by")], {**cfg, **sc.get("voice", {})})]
        parts += [(f"{sc['id']}-{ln['by']}{i}", [i], {**cfg, **cfg["speakers"][ln["by"]]}) for i, ln in enumerate(sc["read"]) if ln.get("by")]
        for name, idx, c in parts:
            text, takes = " ".join(sc["read"][i]["say"] for i in idx), []
            c = c["narrator"] if name == sc["id"] and "narrator" in c else c
            if c.get("engine") == "ming":
                plan.append((sc, name, idx, c, text, None))
                continue
            for seed in c.get("seeds", [11, 23, 37]):
                job = {"text": text, "voice": c.get("name", "ryan"), "instructions": c.get("instructions", ""), "seed": seed,
                       "temperature": c.get("temperature", .9)}
                out = d / f"{name}-{seed}-{hashlib.sha1(json.dumps(job, sort_keys=True).encode()).hexdigest()[:10]}.wav"
                takes.append(out)
                if not out.exists():
                    todo.append((job, out))
            plan.append((sc, name, idx, c, text, takes))
    if todo:
        print(f"- speaking {len(todo)} take(s) with Qwen3", flush=True)
        with Server() as s:
            for job, out in todo:
                s.say(job, out)
    if any(x[-1] is None for x in plan):
        import ming
        if not ming.available():
            raise SystemExit("! the Ming voice engine is not downloaded (see assets/_kit/README.md)")
        with ming.Server() as m:
            plan = [(sc, name, idx, c, text, takes or [ming.scene(m, d, name, [{**sc["read"][i], "quote_next": bool(i + 1 < len(sc["read"]) and sc["read"][i + 1].get("by"))} for i in idx], c)])
                    for sc, name, idx, c, text, takes in plan]
    said = {}
    for sc, name, idx, c, text, takes in plan:
        scored = [(judge(t, text), t) for t in takes]
        got, best = max(scored, key=lambda x: x[0]["score"])
        for j, t in scored:
            print(f"  {'*' if t == best else ' '} {t.stem[:-11]}: words {j['share']:.0%}, added {j['extra']}, odd pauses {j['odd']}, melody {j['melody']:.1f} st", flush=True)
        speed, raw = c.get("speed", 1.0), audio.read_wav(best)
        if c.get("melody"):                                         # how much of the voice's up and down stays
            import melody
            raw = melody.flatten(raw, c["melody"])
        a, lead, _ = audio.breathe(audio.polish(raw, speed, cfg.get("tone", "radio")))
        # word times were read on the raw take: shift them to the polished one
        off = lead / SR - np.argmax(np.abs(raw) > np.percentile(np.abs(raw), 95) * .05) / SR / speed
        timed = [{**w, "start": max(0, w["start"] / speed + off), "end": w["end"] / speed + off} for w in got["timed"]]
        said.setdefault(sc["id"], (sc, {}))[1][name] = (idx, a, timed)
    for sid, (sc, parts) in said.items():
        read = sc["read"]
        idx, a, timed = parts.pop(sid)
        quotes = {q[0][0]: q for q in parts.values()}
        length = {i: timed_q[-1]["end"] - timed_q[0]["start"] for i, (_, _, timed_q) in quotes.items()}
        lines = []
        for n, i in enumerate(idx):                                # the narrator's gap grows by the quotation that sits in it
            gap, j = wait(read[i]), i + 1
            while j in quotes:
                gap, j = gap + length[j] + wait(read[j]), j + 1
            lines.append({**read[i], "hold": None, "pause": gap})
        own = cfg.get("narrator", {}).get("engine") == "ming"      # that voice keeps its own speed and pauses inside a sentence
        if cfg.get("syllables") and not own:                       # each line at the speed the script asks for
            was = pace.speeds(a, lines, timed)
            a, timed, _ = pace.apply(a, lines, timed, cfg["syllables"], cfg.get("run_on") == "natural")
            print(f"  {sid}: syllables/s " + ", ".join(f"{x:.1f}>{y:.1f}" for x, y in zip(was, pace.speeds(a, lines, timed))), flush=True)
        if own:
            pass
        elif cfg.get("run_on") == "natural":
            a, timed = phrase(a, lines, timed, cfg.get("breaths", 2.2))
        elif cfg.get("run_on"):
            a, timed = run_on(a, lines, timed)
        whole, got = fit_pauses(a, lines, timed)
        marks = dict(zip(idx, got))
        for i, (_, b, tq) in sorted(quotes.items()):
            start = marks[i - 1]["end"] + wait(read[i - 1])
            at = int((start - tq[0]["start"]) * SR)
            if at + len(b) > len(whole):
                whole = np.concatenate([whole, audio.room_tone(at + len(b) - len(whole))])
            whole[at:at + len(b)] += b
            marks[i] = {"text": read[i]["text"], "start": round(start, 3), "end": round(start + length[i], 3)}
        audio.write_wav(targets[sid], whole)
        Path(str(targets[sid])[:-4] + ".json").write_text(json.dumps([marks[i] for i in range(len(read))]), encoding="utf-8")
