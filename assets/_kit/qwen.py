"""Narration with Qwen3-TTS 1.7B CustomVoice (Apache 2.0) through speech.cpp (MIT), local, on the graphics chip.

A whole scene is spoken in ONE take, so the melody runs on from sentence to sentence. Several takes are made,
each is read back by the speech model (align.py), and the one that says every word with the most life in it wins.
Only then are the pauses between sentences stretched to what the script asks; words are never cut or moved.

    voice = dict(engine="qwen", name="ryan", instructions="...", seeds=[11, 23, 37], temperature=.9, speed=1.0)
    a scene may override with  "voice": {"seeds": [...], "instructions": "..."}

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
    return {"share": share, "extra": extra, "odd": odd, "melody": mel, "timed": timed,
            "score": share - .04 * extra - .04 * len(odd) + .01 * min(mel, 4.5)}


def _gap(a, t0, t1):
    """The quietest moment between two sentences, as a sample index."""
    i, j = int(max(0, t0 - .05) * SR), int(min(len(a) / SR, t1 + .12) * SR)
    n = int(.03 * SR)
    if j - i <= n:
        return (i + j) // 2
    e = np.convolve(a[i:j] ** 2, np.ones(n) / n, "valid")
    return i + int(e.argmin()) + n // 2


def fit_pauses(a, lines, timed):
    """Move sentences apart (never closer than the narrator left them, unless the gap is over twice the script's)."""
    counts, cuts, k = [len(ln["say"].split()) for ln in lines], [], 0
    for n, ln in zip(counts[:-1], lines):
        k += n
        t0, t1 = timed[k - 1]["end"], timed[k]["start"]
        cuts.append((_gap(a, t0, t1), max(0., t1 - t0), ln["pause"]))
    ed = int(.012 * SR)
    ramp = np.linspace(0, 1, ed, dtype=np.float32)
    edges, out, marks, pos, k = [0] + [c[0] for c in cuts] + [len(a)], [], [], 0, 0
    for i, ln in enumerate(lines):
        seg = a[edges[i]:edges[i + 1]].copy()
        if i:
            seg[:ed] *= ramp
        if i < len(cuts):
            seg[-ed:] *= ramp[::-1]
        first, last = timed[k], timed[k + counts[i] - 1]
        marks.append({"text": ln.get("text", ln["say"]), "start": round(pos / SR + first["start"] - edges[i] / SR, 3),
                      "end": round(pos / SR + last["end"] - edges[i] / SR, 3)})
        out.append((pos, seg))
        pos += len(seg)
        if i < len(cuts):
            _, has, want = cuts[i]
            pos += int(max(0., want - has) * SR)
        k += counts[i]
    whole = audio.room_tone(pos)
    for at, seg in out:
        whole[at:at + len(seg)] += seg
    return whole, marks


def narrate(ep, vdir, targets, cfg):
    """Write one wav + sentence marks per scene in `targets` ({scene id: wav path})."""
    if not available():
        raise SystemExit("! the Qwen voice engine is not downloaded (see assets/_kit/README.md)")
    d, plan, todo = Path(vdir) / "takes", {}, []
    d.mkdir(parents=True, exist_ok=True)
    for sc in ep["scenes"]:
        if sc["id"] not in targets or Path(targets[sc["id"]]).exists():
            continue
        c = {**cfg, **sc.get("voice", {})}
        text = " ".join(ln["say"] for ln in sc["read"])
        for seed in c.get("seeds", [11, 23, 37]):
            job = {"text": text, "voice": c.get("name", "ryan"), "instructions": c.get("instructions", ""), "seed": seed,
                   "temperature": c.get("temperature", .9)}
            out = d / f"{sc['id']}-{seed}-{hashlib.sha1(json.dumps(job, sort_keys=True).encode()).hexdigest()[:10]}.wav"
            plan.setdefault(sc["id"], (sc, c, text, []))[3].append(out)
            if not out.exists():
                todo.append((job, out))
    if todo:
        print(f"- speaking {len(todo)} take(s) with Qwen3 '{cfg.get('name', 'ryan')}'", flush=True)
        with Server() as s:
            for job, out in todo:
                s.say(job, out)
    for sid, (sc, c, text, takes) in plan.items():
        scored = [(judge(t, text), t) for t in takes]
        got, best = max(scored, key=lambda x: x[0]["score"])
        timed = got["timed"]
        for j, t in scored:
            print(f"  {'*' if t == best else ' '} {t.stem[:-11]}: words {j['share']:.0%}, added {j['extra']}, odd pauses {j['odd']}, melody {j['melody']:.1f} st", flush=True)
        speed = c.get("speed", 1.0)
        a, lead, _ = audio.breathe(audio.polish(audio.read_wav(best), speed))
        # word times were read on the raw take: shift them to the polished one
        raw = audio.read_wav(best)
        first = np.argmax(np.abs(raw) > np.percentile(np.abs(raw), 95) * .05) / SR
        off = lead / SR - first / speed
        timed = [{**w, "start": max(0, w["start"] / speed + off), "end": w["end"] / speed + off} for w in timed]
        whole, marks = fit_pauses(a, sc["read"], timed)
        audio.write_wav(targets[sid], whole)
        Path(str(targets[sid])[:-4] + ".json").write_text(json.dumps(marks), encoding="utf-8")
