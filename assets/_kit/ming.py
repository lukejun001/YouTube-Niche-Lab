"""Narration with Ming-3.0-TTS 0.5B (MIT) through audio.cpp (Apache 2.0), local, on the processor.

    voice = dict(engine="qwen", narrator=dict(engine="ming", name="UK_George", seeds=[11, 23]),
                 speakers=dict(tudor=dict(engine="ming", name="US_James"), thoreau=dict(engine="ming", design="An American man ...")))

Every line continues from the sound and the words of the line before it, so tone, speed and loudness carry over from sentence to
sentence as in one reading. Nothing is stretched or cut inside a sentence: speed and pauses there are the voice's own, and only
the gaps between lines are set by the script. (Given a whole scene at once, Ming drops phrases, so it goes line by line.) Each
take is read back by the speech model, and a line without a clean take is tried with more seeds.
Voices: UK_George, UK_Charlotte, US_James, US_Emma, or a described one ("design"). About 6 s of work for a second of speech.

Files (git-ignored): .speech/ming/bin/audiocpp_server, .speech/ming/*.gguf. See README.md. On this kit's Intel graphics
chip the Vulkan backend stopped after 0.3 s, so the processor is used.
"""
import hashlib
import json
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np

import audio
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

    def say(self, text, cfg, seed, out, before=None):
        if not self.p:
            self.start()
        o = {"language": "en", "raw_text": "true", "seed": str(seed)}
        body = {"model": "ming", "input": text, "response_format": "wav", "options": o}
        if before:
            body.update(voice_ref=str(Path(before[0]).resolve()), reference_text=before[1])
        elif "design" in cfg:
            o.update(template_name="voice_design", instruct=cfg["design"])
        else:
            o.update(template_name="ip", voice_id=cfg["name"])
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/audio/speech", json.dumps(body).encode(), {"Content-Type": "application/json"})
        Path(out).write_bytes(urllib.request.urlopen(r, timeout=900).read())


def _trim(a, lead=.03, tail=.08):
    on = np.where(np.convolve(np.abs(a), np.ones(441) / 441, "same") > np.percentile(np.abs(a), 95) * .04)[0]
    a = a[max(0, on[0] - int(lead * SR)):on[-1] + int(tail * SR)].copy()
    n = int(.01 * SR)
    a[:n] *= np.linspace(0, 1, n)
    a[-n:] *= np.linspace(1, 0, n)
    return a


def _take(server, d, text, cfg, seed, before):
    """One reading of a line. before: (sound file, its words) of what this voice said last; the model goes on from there."""
    who = {k: cfg[k] for k in ("name", "design") if k in cfg}
    ref = [hashlib.sha1(before[0].read_bytes()).hexdigest(), before[1]] if before else None
    key = hashlib.sha1(json.dumps(["ming2", text, who, seed, ref]).encode()).hexdigest()[:12]
    out = d / f"ming-{seed}-{key}.wav"
    if not out.exists():
        server.say(text, cfg, seed, out, before)
    return out


def _cut_in(raw):
    """A continued take sometimes begins in the middle of its first sound: loud from the very first moment."""
    return float(np.sqrt(np.mean(raw[:int(.012 * SR)] ** 2))) > .18 * np.percentile(np.abs(raw), 95)


def _flow(a, text):
    """Speed (syllables a second), median pitch (semitones) and loudness (dB) of a reading, to compare it with its neighbour."""
    import flow
    p = flow.pitch(a)[:, 1]
    return (sum(pacing.syllables(x) for x in text.split()) / pace.talking(a, 0, len(a) / SR),
            12 * np.log2(np.median(p)) if len(p) else 0., 20 * np.log10(np.sqrt(np.mean(a[np.abs(a) > .01] ** 2)) + 1e-9))


def scene(server, d, name, lines, cfg):
    """All lines of one voice in a scene, each continued from the one before, nothing stretched. Takes with wrong words are out;
    of the clean ones the one that follows on best is kept."""
    import qwen
    out, before, last = [], None, None
    first = cfg.get("seeds", [11, 23])
    for ln in lines:
        text, best = ln["say"], None
        tiny = sum(pacing.syllables(x) for x in text.split()) < 4      # "Sawdust." has no speed to compare
        tries = [(text, s, before) for s in first + [s for s in MORE if s not in first]]
        if "..." in text:                                    # it can take a hesitation for the end of the text
            tries += [(text.replace("...", ""), s, before) for s in first]
        for k, (t, seed, ref) in enumerate(tries):
            if k >= len(first) and best[1]["share"] == 1 and best[1]["extra"] == 0 and not best[-1] and best[5] < .25:
                break
            f = _take(server, d, t, cfg, seed, ref)
            raw = audio.read_wav(f)
            j, a, cut = qwen.judge(f, text), _trim(raw), _cut_in(raw)
            fl = _flow(a, text)
            jump = 0 if last is None or tiny else max(0, abs(np.log(fl[0] / last[0])) - .22) + .06 * max(0, abs(fl[1] - last[1]) - 1.5) + .04 * max(0, abs(fl[2] - last[2]) - 1)
            score = j["score"] - .4 * cut - .5 * jump - (0 if tiny else .3 * max(0, abs(np.log(fl[0] / 4.9)) - .22))
            if best is None or score > best[0]:
                best = (score, j, a, seed, fl, jump, f, cut)
        _, j, a, seed, fl, jump, f, cut = best
        lost = [w["w"] for w in j["timed"] if not w["matched"]]
        print(f"  {name}: seed {seed}, words {j['share']:.0%}, added {j['extra']}, {fl[0]:.1f} syl/s, jump {jump:.2f}{' LOST ' + str(lost) if lost else ''}{' CUT IN' if cut else ''}: {text[:50]}", flush=True)
        out += [_trim(audio.read_wav(f), .12, .2), np.zeros(int(.4 * SR), np.float32)]      # a "b" begins very softly: leave it room
        # what it hears before the next line: this one, with the line before it when this one is very short
        mem = [(a, text)] if before is None or len(a) > 3 * SR else [(audio.read_wav(before[0])[-7 * SR:], None), (a, text)]
        if len(mem) == 2 and len(audio.read_wav(before[0])) <= 7 * SR:
            mem[0] = (mem[0][0], before[1])
        else:
            mem = mem[-1:]
        words = " ".join(t for _, t in mem)
        sound = np.concatenate([x for m, _ in mem for x in (m, np.zeros(int(.35 * SR), np.float32))])
        before = (d / f"{name}-before-{hashlib.sha1(sound.tobytes()).hexdigest()[:10]}.wav", words)
        if not before[0].exists():
            audio.write_wav(before[0], sound)
        last = last if tiny else fl
    whole = np.concatenate(out[:-1])                         # one level for the scene, so its own louder and softer moments stay
    whole *= .12 / np.sqrt(np.mean(whole[np.abs(whole) > .01] ** 2))
    key = hashlib.sha1(json.dumps([[ln["say"] for ln in lines], cfg, "5"], sort_keys=True).encode()).hexdigest()[:10]
    p = d / f"{name}-ming-{key}.wav"
    audio.write_wav(p, whole * min(1, .98 / np.abs(whole).max()))
    p.with_suffix(".words.json").unlink(missing_ok=True)
    return p
