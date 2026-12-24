"""Narration with Ming-3.0-TTS 0.5B (MIT) through audio.cpp (Apache 2.0), local, on the processor.

    voice = dict(engine="qwen", narrator=dict(engine="ming", name="UK_George", seeds=[11, 23]),
                 speakers=dict(tudor=dict(engine="ming", name="US_James"), thoreau=dict(engine="ming", design="An American man ...")))

Lines that follow each other closely are read together as one passage, so tone, speed and loudness carry over as in one
reading; a new passage starts where the film pauses for its pictures. Nothing is stretched or cut inside a sentence, only the
gaps between lines are set by the script. Each take is read back by the speech model and checked for noise and chopped sounds
(clean.py); the clean, complete ones compete on how well they follow on. A passage without such a take is split in two.
(The engine can also continue from a recording, "voice_ref" + "reference_text". Don't feed it its own takes: every step chops
the first sound of the next line and adds a hum that grows from line to line.)
Voices: UK_George, UK_Charlotte, US_James, US_Emma, or a described one ("design"). About 6 s of work for a second of speech.

Files (git-ignored): .speech/ming/bin/audiocpp_server, .speech/ming/*.gguf. See README.md. On this kit's Intel graphics
chip the Vulkan backend stopped after 0.3 s, so the processor is used.
"""
import difflib
import hashlib
import json
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np

import align
import audio
import clean
import pace
import pacing
from audio import SR

HOME = Path(__file__).resolve().parent / ".speech" / "ming"
EXE = HOME / "bin" / ("audiocpp_server.exe" if os.name == "nt" else "audiocpp_server")
MODEL = HOME / "ming-3.0-tts-0.5b-bf16.gguf"
MORE = [37, 41, 53, 67]                                  # extra seeds for a line that fails


def available():
    return EXE.exists() and MODEL.exists()


class Server:
    """The engine, loaded once, on this computer only, started when the first line needs it."""
    p = None

    def __enter__(self):
        return self

    def start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.p = subprocess.Popen([str(EXE), "--backend", "cpu", "--threads", "6", "--host", "127.0.0.1", "--port", str(self.port), "--no-ui",
                                   "--model", str(MODEL), "--family", "ming3_tts", "--model-id", "ming", "--task", "tts"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(180):
            if self.p.poll() is not None:
                raise RuntimeError("the Ming voice engine stopped while loading")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2).read()
                return
            except OSError:
                time.sleep(1)
        raise RuntimeError("the Ming voice engine did not start")

    def __exit__(self, *_):
        if self.p:
            self.p.terminate()
            self.p.wait(20)

    def say(self, text, cfg, seed, out):
        if not self.p:
            self.start()
        o = {"language": "en", "raw_text": "true", "seed": str(seed)}
        if "design" in cfg:
            o.update(template_name="voice_design", instruct=cfg["design"])
        else:
            o.update(template_name="ip", voice_id=cfg["name"])
        body = {"model": "ming", "input": text, "response_format": "wav", "options": o}
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/audio/speech", json.dumps(body).encode(), {"Content-Type": "application/json"})
        part = Path(out).with_suffix(".part")                    # a run that is stopped leaves no half take behind
        part.write_bytes(urllib.request.urlopen(r, timeout=900).read())
        part.replace(out)


def _trim(a, lead=.03, tail=.08):
    on = np.where(np.convolve(np.abs(a), np.ones(441) / 441, "same") > np.percentile(np.abs(a), 95) * .04)[0]
    a = a[max(0, on[0] - int(lead * SR)):on[-1] + int(tail * SR)].copy()
    n = int(.01 * SR)
    a[:n] *= np.linspace(0, 1, n)
    a[-n:] *= np.linspace(1, 0, n)
    return a


def soften(a, fade=.14, quiet=-45, gap=.12):
    """The engine switches the end of a phrase off: the voice dies away to about -25 dB and then stops dead. Let it run out
    instead: before every silence the last moment, from where the voice is already falling, fades to nothing."""
    m = int(.005 * SR)
    v = np.sqrt(np.mean(a[np.abs(a) > .01] ** 2))
    e = 20 * np.log10(np.sqrt(np.convolve(a ** 2, np.ones(2 * m) / (2 * m), "same")[::m]) / v + 1e-6)
    still, i, out = e < quiet, 1, a.copy()
    while i < len(e):
        if still[i] and not still[i - 1] and still[i:i + int(gap / .005)].all():
            j = i - 1
            while j > 0 and i - j < fade / .005 and e[j - 1] < -12:
                j -= 1
            if i - j > 2:
                n = (i - j) * m
                out[j * m:j * m + n] *= .5 + .5 * np.cos(np.linspace(0, np.pi, n))
                stop = min(len(a), (i + int(gap / .005)) * m)
                out[i * m:stop] *= 0
        i += 1
    return out


def _take(server, d, text, cfg, seed):
    who = {k: cfg[k] for k in ("name", "design") if k in cfg}
    out = d / f"ming-{seed}-{hashlib.sha1(json.dumps(['ming3', text, who, seed]).encode()).hexdigest()[:12]}.wav"
    if not out.exists():
        server.say(text, cfg, seed, out)
    return out


def passages(lines, words=42, pause=.9):
    """Lines grouped into what is read in one go: a longer pause, a moment for the pictures or a quotation starts a new group."""
    out = []
    for ln in lines:
        n = len(ln["say"].split())
        if out and not (prev.get("hold") or prev.get("quote_next") or float(prev.get("pause", .35)) > pause) \
                and sum(len(x["say"].split()) for x in out[-1]) + n <= words:
            out[-1].append(ln)
        else:
            out.append([ln])
        prev = ln
    return out


def _flow(a, lines, timed):
    """Per line: speed (syllables a second), median pitch (semitones), loudness (dB). None for a line too short to compare."""
    import flow
    p, out, k = flow.pitch(a), [], 0
    for ln in lines:
        w = ln["say"].split()
        t0, t1 = timed[k]["start"], timed[k + len(w) - 1]["end"] + .05
        k, n = k + len(w), sum(pacing.syllables(x) for x in w)
        x, q = a[int(t0 * SR):int(t1 * SR)], p[(p[:, 0] >= t0) & (p[:, 0] <= t1), 1]
        out.append(None if n < 4 or not len(q) else (n / pace.talking(a, t0, t1), 12 * np.log2(np.median(q)), 20 * np.log10(np.sqrt(np.mean(x[np.abs(x) > .01] ** 2)) + 1e-9)))
    return out


def _jump(x, y):
    """How much more than a reader's usual change there is between two lines."""
    if not x or not y:
        return 0.
    return max(0, abs(np.log(y[0] / x[0])) - .22) + .06 * max(0, abs(y[1] - x[1]) - 1.5) + .04 * max(0, abs(y[2] - x[2]) - 1)


def _added(heard, text):
    """Words the voice added. The speech model often hears "the" in the last breath of a word before a comma ("six, the"), in every
    take alike; measured, nothing is there but the end of the word, so a short one at that place is not counted."""
    want, have, last = [], [], []
    for w in text.split():
        t = align.norm(w)
        want += t
        last += [False] * (len(t) - 1) + [not w[-1].isalnum()] if t else []
    for w in heard:
        have += [(t, w["end"] - w["start"]) for t in align.norm(w["w"])]
    n = 0
    for op, a0, _, b0, b1 in difflib.SequenceMatcher(None, want, [t for t, _ in have], autojunk=False).get_opcodes():
        if op == "insert":
            breath = b1 - b0 == 1 and have[b0][0] == "the" and have[b0][1] < .2 and a0 and last[a0 - 1]
            n += 0 if breath else b1 - b0
    return n


def _halves(text):
    """A sentence cut at the comma nearest its middle, or None when a half would be under five words."""
    w = text.split()
    cut = [i + 1 for i in range(4, len(w) - 5) if w[i].endswith(",")]
    if cut:
        i = min(cut, key=lambda i: abs(i - len(w) / 2))
        return " ".join(w[:i]), " ".join(w[i:])


def _read(server, d, name, group, cfg, last, gap=.4):
    """The best clean take of a passage, as [(sound, flow of its last line, seconds of silence after it)]. When every take has a
    fault the passage is split in two; a single sentence that keeps losing words is read in two halves."""
    import qwen
    text, best = " ".join(ln["say"] for ln in group), None
    first = cfg.get("seeds", [11, 23])
    tries = [(text, s) for s in first + [s for s in MORE if s not in first]]
    if "..." in text and len(group) == 1:                        # it can take a hesitation for the end of the text
        tries += [(text.replace("...", ""), s) for s in first]
    if len(group) > 1:
        tries = tries[:len(first) + 2]
    for k, (t, seed) in enumerate(tries):
        if k >= len(first) and best[1] and best[2] < .3:
            break
        f = _take(server, d, t, cfg, seed)
        a = audio.read_wav(f)
        j, bad = qwen.judge(f, text), clean.raw(a)
        fl = _flow(a, group, j["timed"])
        jump = max(_jump(x, y) for x, y in zip([last] + fl, fl))
        extra = _added(j["heard"], text)
        good = j["share"] == 1 and extra == 0 and not bad
        slow = np.mean([max(0, abs(np.log(x[0] / 4.9)) - .06) for x in fl if x] or [0])
        score = j["score"] + .04 * (j["extra"] - extra) + good - .3 * len(bad) - .5 * jump - .6 * slow
        if best is None or score > best[0]:
            best = (score, good, jump, a, seed, fl, j, bad)
    _, good, jump, a, seed, fl, j, bad = best
    if not good and len(group) > 1:
        h = len(group) // 2
        one = _read(server, d, name, group[:h], cfg, last)
        return one + _read(server, d, name, group[h:], cfg, one[-1][1], gap)
    if j["share"] < 1 and _halves(text):
        x, y = _halves(text)
        one = _read(server, d, name, [{"say": x}], cfg, last, 0.)
        return one + _read(server, d, name, [{"say": y}], cfg, one[-1][1], gap)
    lost = [w["w"] for w in j["timed"] if not w["matched"]]
    print(f"  {name}: seed {seed}, words {j['share']:.0%}, added {j['extra']}, " + "/".join(f"{x[0]:.1f}" if x else "-" for x in fl)
          + f" syl/s, jump {jump:.2f}{' LOST ' + str(lost) if lost else ''}{' NOT CLEAN ' + str(bad) if bad else ''}: {text[:50]}", flush=True)
    return [(_trim(soften(a), .12, .6 if gap else .12), next((x for x in reversed(fl) if x), last), gap)]


def scene(server, d, name, lines, cfg):
    """All lines of one voice in a scene in one file, passage by passage."""
    out, last = [], None
    for g in passages(lines):
        for a, last, gap in _read(server, d, name, g, cfg, last):
            out += [a, np.zeros(int(gap * SR), np.float32)]
    whole = np.concatenate(out[:-1])                         # one level for the scene, so its own louder and softer moments stay
    whole *= .12 / np.sqrt(np.mean(whole[np.abs(whole) > .01] ** 2))
    key = hashlib.sha1(json.dumps([[ln["say"] for ln in lines], cfg, "10"], sort_keys=True).encode()).hexdigest()[:10]
    p = d / f"{name}-ming-{key}.wav"
    audio.write_wav(p, whole * min(1, .98 / np.abs(whole).max()))
    p.with_suffix(".words.json").unlink(missing_ok=True)
    return p
