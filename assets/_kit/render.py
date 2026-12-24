"""Build a complete YouTube video package from an episode folder.

    python assets/_kit/render.py assets/visual-riddles            # full 1080p render
    python assets/_kit/render.py assets/visual-riddles --stills   # quick review PNGs only
    python assets/_kit/render.py assets/visual-riddles --preview  # 540p/15fps draft MP4

An episode folder holds:
    episode.json  script (narration per scene), metadata, thumbnail names
    scenes.py     plan(scene, voice_seconds) -> (duration, voice_at)
                  frame(scene, t, duration, canvas)
                  sfx(scene, duration) -> [(seconds, kind), ...]        (optional)
                  background(scene, canvas)                              (optional)
                  thumbnail(name, canvas)                                (optional)
    voice/<scene_id>.wav   optional human recordings that replace the TTS line

Outputs go to <episode>/out/: video.mp4, captions.srt, thumbnail-*.png,
metadata.md, script.md, timeline.json, mix.wav, stills/.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
import align  # noqa: E402
import audio  # noqa: E402
from canvas import Canvas  # noqa: E402

SR = audio.SR
W, H = 1920, 1080          # logical frame size; episode.json "frame": [w, h] overrides


def load_module(ep_dir):
    spec = importlib.util.spec_from_file_location("episode_scenes", ep_dir / "scenes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ts(sec):
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def srt_ts(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def caption_chunks(text, maxlen=84):
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        words, cur = sent.split(), ""
        n = math.ceil(len(sent) / maxlen)                      # a long sentence is split evenly, never leaving one word alone
        limit = maxlen if n < 2 else min(maxlen, len(sent) / n + 8)
        for w in words:
            if cur and len(cur) + 1 + len(w) > limit:
                out.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            out.append(cur)
    return out


def wrap2(s, width=42):
    if len(s) <= width:
        return s
    mid = len(s) // 2
    left, right = s.rfind(" ", 0, mid + 1), s.find(" ", mid)
    cut = left if right == -1 or (left != -1 and mid - left <= right - mid) else right
    return s[:cut] + "\n" + s[cut + 1:]


# -- steps ----------------------------------------------------------------------------
def build_voice(ep, ep_dir, out, args):
    vdir = out / "voice"
    vdir.mkdir(parents=True, exist_ok=True)
    vcfg = ep.get("voice", {})
    engine = args.engine or vcfg.get("engine", "windows")
    if engine == "kokoro" and not audio.kokoro_available():
        print("! kokoro not installed (see assets/_kit/README.md); falling back to the Windows voice")
        engine = "windows"
    default_voice = "am_michael" if engine == "kokoro" else "Microsoft David Desktop"
    voice = args.voice or (vcfg.get("name") if vcfg.get("engine", "windows") == engine else None) or default_voice
    rate = args.rate if args.rate is not None else vcfg.get("rate", 0)
    speed = vcfg.get("speed", 0.95)
    pause = vcfg.get("pause", 0.32)
    paths, jobs = {}, []
    for sc in ep["scenes"]:
        say = sc.get("say") or sc.get("narration")
        if not say:
            continue
        user = ep_dir / "voice" / f"{sc['id']}.wav"
        if user.exists():
            paths[sc["id"]] = ("user", user)
            continue
        if engine in ("chatterbox", "qwen"):
            say = json.dumps([sc.get("read"), vcfg, sc.get("voice")] if engine == "qwen" else [sc.get("read"), vcfg], sort_keys=True)
        h = hashlib.sha1(f"{say}|{engine}|{voice}|{rate}|{speed}|{pause}".encode()).hexdigest()[:10]
        p = vdir / f"{sc['id']}-{h}.wav"
        paths[sc["id"]] = ("tts", p)
        if not p.exists():
            jobs.append({"text": say, "out": p})
    if engine in ("chatterbox", "qwen") and not args.no_tts:
        speak = audio.tts_chatterbox
        if engine == "qwen":
            import qwen
            speak = qwen.narrate
        speak(ep, vdir, {sc["id"]: p for sc in ep["scenes"] if (p := (paths.get(sc["id"]) or (0, 0))[1])
                                        and paths[sc["id"]][0] == "tts"}, vcfg)
        jobs = []
    if jobs:
        if args.no_tts:
            print(f"! --no-tts: {len(jobs)} line(s) get silent placeholders timed at ~2.6 words/s")
            for j in jobs:
                audio.write_wav(j["out"], audio.silent_placeholder(j["text"]))
        elif engine == "kokoro":
            print(f"- speaking {len(jobs)} line(s) with Kokoro '{voice}'")
            audio.tts_kokoro(jobs, voice, speed, pause)
        elif not audio.tts_available():
            print(f"! no TTS: {len(jobs)} line(s) get silent placeholders timed at ~2.6 words/s")
            for j in jobs:
                audio.write_wav(j["out"], audio.silent_placeholder(j["text"]))
        else:
            print(f"- speaking {len(jobs)} line(s) with '{voice}'")
            audio.tts_windows(jobs, voice, rate)
    clips = {}
    for sid, (kind, p) in paths.items():
        a = audio.read_wav(p)
        marks = Path(str(p)[:-4] + ".json")
        if kind == "tts" and marks.exists():      # kokoro: already trimmed, sentence marks known
            clips[sid] = a
            MARKS[sid] = json.loads(marks.read_text(encoding="utf-8"))
            VOICE_FILES[sid] = p
        else:
            clips[sid] = audio.trim(a) if kind == "tts" else a
            if len(clips[sid]) == len(a):
                VOICE_FILES[sid] = p
            else:                                  # trimmed: word times must come from the trimmed clip
                used = vdir / f"{Path(p).stem}.used.wav"
                if not used.exists():
                    audio.write_wav(used, clips[sid])
                VOICE_FILES[sid] = used
    return clips


MARKS = {}
VOICE_FILES = {}           # scene id -> wav whose sample 0 is where the scene's voice starts


def word_times(ep, sc):
    """Script words of a scene timed from its own voice audio (None when the speech model is missing)."""
    if ep.get("sync", {}).get("words", True) is False or sc["id"] not in VOICE_FILES or not align.available():
        return None
    text = sc.get("narration") or ""
    return align.align(text, align.words(VOICE_FILES[sc["id"]]))


def sentence_marks(sc, vlen):
    """Sentence start/end times inside the voice clip; estimated by length when unknown."""
    if sc["id"] in MARKS:
        return MARKS[sc["id"]]
    text = sc.get("narration") or ""
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p]
    total = sum(len(p) for p in parts) or 1
    out, t = [], 0.0
    for p in parts:
        d = vlen * len(p) / total
        out.append({"text": p, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out


def build_timeline(ep, mod, clips):
    tl, t = [], 0.0
    for sc in ep["scenes"]:
        v = clips.get(sc["id"])
        vlen = len(v) / SR if v is not None else 0.0
        if hasattr(mod, "plan"):
            dur, voice_at = mod.plan(sc, vlen)
        else:
            dur, voice_at = vlen + 0.8, 0.3
        sc["_sentences"] = [{**m, "start": m["start"] + voice_at, "end": m["end"] + voice_at}
                            for m in sentence_marks(sc, vlen)] if vlen else []
        last = ((sc.get("read") or [{}])[-1].get("hold") or {}).get("len")
        if last and sc["_sentences"]:                         # the scene ends on a picture: the voice layer stops before it
            dur = max(dur, sc["_sentences"][-1]["end"] + float(last) + float(sc.get("tail", 0)))
        timed = word_times(ep, sc) if vlen else None
        sc["_words"] = [{**w, "start": w["start"] + voice_at, "end": w["end"] + voice_at}
                        for w in timed] if timed else []
        # a small first word ("A") can be heard at the wrong end of a long silence: the line's true start is known
        lines, k = sc.get("read") or [], 0
        if len(lines) == len(sc["_sentences"]) and sum(len(x["text"].split()) for x in lines) == len(sc["_words"]):
            for ln, s in zip(lines, sc["_sentences"]):
                n = len(ln["text"].split())
                for w in sc["_words"][k:k + n]:
                    if w["start"] < s["start"] - .05:
                        w["start"], w["end"] = s["start"], max(w["end"], s["start"] + .08)
                    if w["end"] > s["end"] + .3:
                        w["end"] = max(s["end"], w["start"] + .08)
                k += n
        # leads measured on the reference channel (assets/_research/fern-sync.md): shots and labels arrive
        # ~0.3 s before their word; an accent word pops just ahead of it
        sc["_word_lead"] = ep.get("sync", {}).get("lead", 0.3)
        sc["_accent_lead"] = ep.get("sync", {}).get("accent_lead", 0.1)
        tl.append({"id": sc["id"], "start": round(t, 3), "dur": round(dur, 3),
                   "voice_at": round(voice_at, 3), "voice_len": round(vlen, 3)})
        t += dur
    return tl, t


def place_cues(mod, ep, tl):
    """Beds and single sounds for every shot, from the episode's SOUND table: shot or set name ->
    {"bed": [(recording, level)], "hit": [(seconds into the shot, recording, level, from, length)]}."""
    beds, hits = [], []
    for item, sc in zip(tl, ep["scenes"]):
        shots = sc.get("shots") or []
        st = [q["start"] for q in mod.shot_list(sc, item["dur"])] + [item["dur"]]
        for sh, a, b in zip(shots, st, st[1:]):
            nm = sh.get("shot") or sh["type"]
            snd = mod.SOUND.get(sh.get("sound") or nm) or mod.SOUND.get(nm.split("_")[0]) or {}
            for rid, lv in snd.get("bed", []):
                last = next((x for x in reversed(beds) if x[2] == rid), None)
                if last and abs(last[1] - (item["start"] + a)) < .05 and last[3] == lv:
                    last[1] = item["start"] + b                # the same place continues: no restart at the cut
                else:
                    beds.append([item["start"] + a, item["start"] + b, rid, lv])
            hits += [(item["start"] + a + t, rid, lv, frm, ln) for t, rid, lv, frm, ln in snd.get("hit", [])]
    return beds, hits


def place_moments(mod, ep, tl):
    """(moments, loud sounds) in film time. A shot's "loud": [[seconds, recording, level, from, length]] is what one hears
    happen while the narrator is silent; level 1 = as loud as the voice at its loudest."""
    spans, loud = [], []
    for item, sc in zip(tl, ep["scenes"]):
        spans += [(item["start"] + a, item["start"] + b, kind, dip) for a, b, kind, dip in mod.docu.moments(sc, item["dur"])]
        for sh, st in zip(sc.get("shots") or [], mod.shot_list(sc, item["dur"])):
            loud += [(item["start"] + st["start"] + t, rid, lv, frm, ln) for t, rid, lv, frm, ln in sh.get("loud", [])]
    return spans, loud


def _level(x, active=None):
    """Loudness (dB) of a layer where it plays: median of its half-second levels, silence left out."""
    h = SR // 2
    e = np.sqrt(np.mean(x[: len(x) // h * h].reshape(-1, h) ** 2, axis=1))
    e = e[e > max(1e-5, e.max() * .05)] if active is None else e[active(len(e))]
    return 20 * np.log10(np.median(e) + 1e-9) if len(e) else -90.0


# how the sound moves while the pictures talk: music and places in dB against their usual level, at the start and the end of the moment
MOMENTS = {"answer": dict(music=(11, 8), amb=(12, 10)), "montage": dict(music=(14, 14), amb=(8, 8)), "open": dict(music=(2, 8), amb=(14, 9)),
           "reveal": dict(music=(-3, 9), amb=(0, 8)), "hush": dict(music=(-12, -9), amb=(3, 6)), "end": dict(music=(8, 5), amb=(8, 5))}


def moment_gains(spans, n, action=0.0):
    """Gain curves (dB) for music and places over the moments of a film. "dip" seconds of near silence come first: the
    held breath before something happens. The sound is back down just before the narrator speaks."""
    out = {}
    for name in ("music", "amb"):
        ts, db = [0.0], [0.0]
        for a, b, kind, dip in spans:
            g0, g1 = (x + (action if kind in ("answer", "montage", "open") else 0) for x in MOMENTS[kind][name])
            back = max(a + dip + .3, b - .35)
            ts += [max(ts[-1] + .001, a - .05)] + ([a + .08, a + dip] if dip else []) + [a + dip + (.07 if dip else .5), back, b + .15]
            db += [0.0] + ([-13.0, -13.0] if dip else []) + [g0, g1, 0.0]
        ts = np.maximum.accumulate(np.array(ts))
        out[name] = 10 ** (np.interp(np.arange(n) / SR, ts, db).astype(np.float32) / 20)
    return out


def balance(ep, voice, fx, amb, music, loud=None, spans=None):
    """"mix": {"music": dB under the voice while nobody speaks, "amb": same, "duck": how much further down both go
    under speech, "fx_peak": loudest effect against the voice's peak (dB), "action": extra dB for everything in the
    moments where something happens}. Nothing is squeezed: quiet stays quiet."""
    cfg = {"music": 11, "amb": 15, "duck": 6, "fx_peak": 1, "action": 0, "voice_peaks": 4, "clear": 6, "width": 0, **ep["mix"]}
    voice = audio.tame(voice, np.percentile(np.abs(voice), 99.9) * 10 ** (-cfg["voice_peaks"] / 20))
    v = _level(voice)
    hold, soft = int(.35 * SR), int(.45 * SR)               # stays down across breaths, comes up only in real pauses
    e = audio._movavg(np.abs(voice), int(.05 * SR)) > 10 ** (v / 20) * .08
    c = np.concatenate([[0], np.cumsum(e.astype(np.int64))])
    i = np.arange(len(voice))
    talk = (c[np.minimum(i + hold, len(voice))] - c[np.maximum(i - hold, 0)]) > 0
    g = 10 ** (-cfg["duck"] / 20 * audio._movavg(talk.astype(np.float32), soft))
    out = voice.copy()
    gains = moment_gains([(float(a), float(b), str(k), float(d)) for a, b, k, d in spans], len(voice), cfg["action"]) if spans is not None and len(spans) else {}
    for name, x in (("music", music), ("amb", amb)):
        lv = _level(x)
        if lv > -80:
            out += x * g * 10 ** ((v - cfg[name] - lv) / 20) * gains.get(name, 1)
    if loud is not None:
        out += loud * 10 ** (cfg["action"] / 20) / .55 * np.percentile(np.abs(voice), 99.9)
    env = 1.25 * audio._movavg(np.abs(fx), int(.12 * SR))  # an effect never outranks the narrator while they speak
    room = 10 ** ((v - cfg.get("fx", 4)) / 20)
    fx = fx * audio._movavg(np.where(talk & (env > room), room / np.maximum(env, 1e-6), 1).astype(np.float32), int(.08 * SR))
    pk = np.max(np.abs(fx))
    if pk > 0:
        out += fx * min(1.0, np.percentile(np.abs(voice), 99.9) * 10 ** (cfg["fx_peak"] / 20) / pk) * (1 - .3 * talk)
    rest = out - voice                                      # nothing comes too close to the narrator's words
    env = np.sqrt(np.maximum(audio._movavg(rest ** 2, int(.3 * SR)), 1e-12))
    near = audio._movavg(e.astype(np.float32), int(.3 * SR)) > 0
    rest *= audio._movavg(np.where(near, np.minimum(1, 10 ** ((v - cfg["clear"]) / 20) / env), 1).astype(np.float32), int(.2 * SR))
    if cfg["width"]:                                        # the voice stays in the middle, everything else opens to the sides
        side = _side(rest) * cfg["width"]
        return np.stack([voice + rest + side, voice + rest - side], 1)
    return voice + rest


def _side(x):
    """The difference between left and right for a mono layer: the same sound smeared over 30 ms in a fixed pattern of tiny
    echoes. Played on one speaker it cancels out completely, so nothing is lost there."""
    r = np.random.default_rng(5)
    n = int(.03 * SR)
    k = np.zeros(n, np.float32)
    at = np.arange(24) * n // 24 + r.integers(0, n // 24, 24)
    k[at] = r.choice([-1, 1], 24) * np.exp(-at / n * 2)
    k /= np.sqrt((k ** 2).sum())
    m = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(k, m), m)[: len(x)].astype(np.float32)
    return y - audio._movavg(audio._movavg(y, SR // 300), SR // 300)      # deep sounds stay in the middle


def _end(mixed, voice):
    """The film's last sounds fade out after the last word instead of being cut off."""
    said = np.where(np.abs(voice[: len(mixed)]) > .01)[0]
    f = min(int(2.2 * SR), len(mixed) - (said[-1] + int(.2 * SR) if len(said) else 0))
    if f > 1:
        r = .5 + .5 * np.cos(np.linspace(0, np.pi, f, dtype=np.float32))
        mixed[-f:] *= r if mixed.ndim == 1 else r[:, None]


def write_mix(path, mixed, target=-14.0):
    """Catch only the loudest peaks and finish at the film's loudness, so that the last step (loudnorm) is one plain gain.
    With too little room for its gain it would level the film by itself, and flatten the moments that should be loud."""
    raw = path.with_name("mix_raw.wav")
    audio.write_wav(raw, mixed)
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-i", str(raw), "-af",
                    "anull", "-ar", str(SR), "-c:a", "pcm_f32le", str(path)], check=True)
    half, gain = path.with_name("mix_half.wav"), 0.0
    path.replace(half)
    for _ in range(4):
        subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-i", str(half), "-af",
                        f"volume={gain:.2f}dB,aresample={4 * SR},alimiter=limit=0.80:attack=2:release=40:level=false", "-ar", str(SR), "-c:a", "pcm_s16le", str(path)], check=True)
        got = re.search(r"measured_I=(-?[\d.]+)", loudnorm_filter(shutil.which("ffmpeg"), path))
        if not got or abs(target - float(got[1])) < .15:
            break
        gain += target - float(got[1])
    raw.unlink()
    half.unlink()


def build_audio(ep, mod, tl, total, clips, out):
    n = int(total * SR) + SR
    voice = np.zeros(n, np.float32)
    fx = np.zeros(n, np.float32)
    used = {}
    for item, sc in zip(tl, ep["scenes"]):
        v = clips.get(sc["id"])
        if v is not None:
            i = int((item["start"] + item["voice_at"]) * SR)
            voice[i:i + len(v)] += v[: n - i]
        if hasattr(mod, "sfx"):
            for at, kind in mod.sfx(sc, item["dur"]):
                used[kind] = used.get(kind, -1) + 1        # a different take each time a kind repeats
                s = audio.sfx(kind, used[kind])
                i = int((item["start"] + at) * SR)
                if 0 <= i < n:
                    fx[i:i + len(s)] += s[: n - i]
    amb = np.zeros(n, np.float32)
    if hasattr(mod, "SOUND"):                               # the places on screen, shot by shot
        amb = audio.place(total, *place_cues(mod, ep, tl), getattr(mod, "CALM", ()))[:n]
    cues = []
    for item, sc in zip(tl, ep["scenes"]):
        if sc.get("ambience") and not hasattr(mod, "SOUND"):
            a = audio.ambience(sc["ambience"], item["dur"], seed=len(cues) + 9) * sc.get("ambience_level", 1.0)
            i = int(item["start"] * SR)
            amb[i:i + len(a)] += a[: n - i]
        if hasattr(mod, "music_cues"):
            for at, kind in mod.music_cues(sc, item["dur"]):
                cues.append((item["start"] + at, kind))
                if kind == "drop":                          # the music comes back with an impact
                    used["impact"] = used.get("impact", -1) + 1
                    s_ = audio.sfx("impact", used["impact"])
                    j = int((item["start"] + at - 0.03) * SR)
                    if 0 <= j < n:
                        fx[j:j + len(s_)] += s_[: n - j] * 0.8
                if kind == "lift":
                    used["riser"] = used.get("riser", -1) + 1
                    s_ = audio.sfx("riser", used["riser"])
                    j = int((item["start"] + at) * SR) - len(s_)
                    if j >= 0:
                        fx[j:j + len(s_)] += s_ * 0.6
    music = np.zeros(n, np.float32)
    mcfg = ep.get("music", {})
    if mcfg.get("style") == "score":            # composed from recordings, one mood per scene (score.py)
        import score
        m = score.build([(sc.get("score"), it["dur"]) for it, sc in zip(tl, ep["scenes"])])
    elif mcfg.get("style") == "dark":
        m = audio.music_dark(total, bpm=mcfg.get("bpm", 64))
    else:
        m = audio.music_bed(total, bpm=mcfg.get("bpm", 84))
    if cues:
        m = audio.music_automation(m, cues)
    music[: len(m)] = m
    if ep.get("mix"):                          # every layer set by measurement against the voice
        extra = {}
        if hasattr(mod, "docu") and hasattr(mod, "SOUND"):
            spans, hits = place_moments(mod, ep, tl)
            extra = dict(loud=audio.place(total, [], hits)[:n], spans=np.array(spans, dtype=str))
        np.savez(out / "stems.npz", voice=voice, fx=fx, amb=amb, music=music, **extra)      # so `--rebalance` takes seconds
        mixed = balance(ep, voice, fx, amb, music, **extra)
    else:
        mixed = voice + fx + amb * audio.duck_gain(voice, base=1.0, ducked=0.5) \
            + music * audio.duck_gain(voice, base=ep.get("music", {}).get("level", 0.16))
    if ep.get("mix") and any(sc.get("_words") for sc in ep["scenes"]):
        import pacing
        pacing.report(ep, tl, voice, total, out)
    mixed = mixed[: int(total * SR)]
    _end(mixed, voice)
    try:                                       # sounds streamed for this mix are not kept on this computer
        import sounds
        freed = 0 if os.environ.get("KIT_KEEP_SOUNDS") else sounds.clear_cache()
        if freed:
            print(f"- sounds: streamed {freed / 2**20:.0f} MB of recordings for this mix, cache cleared")
    except Exception:  # noqa: BLE001
        pass
    peak = np.max(np.abs(mixed)) or 1
    mixed = mixed * (0.95 / peak)
    path = out / "mix.wav"
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        audio.write_wav(path, mixed)
        return path
    if ep.get("mix"):
        write_mix(path, mixed, ep["mix"].get("lufs", -14.0))
        return path
    raw = out / "mix_raw.wav"
    audio.write_wav(raw, mixed)
    # gentle bus compression + limiter so loudness normalisation can stay linear
    subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(raw), "-af",
                    "acompressor=threshold=0.08:ratio=4:attack=5:release=120:makeup=3,"
                    "alimiter=limit=0.35:level=false", "-ar", str(SR), str(path)], check=True)
    raw.unlink()
    return path


def build_captions(ep, tl, out):
    lines, k = [], 1
    for item, sc in zip(tl, ep["scenes"]):
        text = sc.get("narration")
        if not text or not item["voice_len"]:
            continue
        chunks = caption_chunks(text)
        words = sc.get("_words")
        if words and len(words) == len(text.split()):
            # each caption shows while its own words are spoken, held up to 0.4 s or the next caption
            spans, k0 = [], 0
            for c in chunks:
                n = len(c.split())
                spans.append((words[k0]["start"], words[k0 + n - 1]["end"]))
                k0 += n
            for i, (c, (a, b)) in enumerate(zip(chunks, spans)):
                nxt = spans[i + 1][0] if i + 1 < len(spans) else item["dur"]
                end = min(b + 0.4, nxt)
                lines.append(f"{k}\n{srt_ts(item['start'] + a)} --> {srt_ts(item['start'] + end)}\n{wrap2(c)}\n")
                k += 1
            continue
        total_chars = sum(len(c) for c in chunks)
        t = item["start"] + item["voice_at"]
        for c in chunks:
            d = item["voice_len"] * len(c) / total_chars
            lines.append(f"{k}\n{srt_ts(t)} --> {srt_ts(t + d)}\n{wrap2(c)}\n")
            k += 1
            t += d
    (out / "captions.srt").write_text("\n".join(lines), encoding="utf-8")


MEDIA_CREDITS = lambda ep: []      # noqa: E731  (set in main when the episode uses docu media)


def media_credits(mod, ep, warn_out):
    """Credit lines for every photo/footage file; uncleared files are listed as warnings."""
    docu_mod = getattr(mod, "docu", None)
    if docu_mod is None or not hasattr(docu_mod, "media_used"):
        return []
    lines = []
    for name, entry in docu_mod.media_used(ep):
        if not entry:
            warn_out.append(f"media/{name} has no entry in media/sources.json (stamped NOT CLEARED)")
            continue
        if entry.get("basis") == "fair_use" and not entry.get("approved_by"):
            warn_out.append(f"media/{name} is fair use and not approved yet (stamped NOT CLEARED)")
        lines.append(entry.get("credit") or name)
    return lines


def build_docs(ep, tl, total, out):
    md = ep.get("metadata", {})
    chapters, warn = [], []
    for item, sc in zip(tl, ep["scenes"]):
        if sc.get("chapter"):
            chapters.append([item["start"], sc["chapter"]])
    for i, (start, name) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else total
        if end - start < 10:
            warn.append(f"chapter '{name}' is {end - start:.1f}s (YouTube needs 10s+)")
    if chapters and chapters[0][0] != 0:
        warn.append("first chapter must start at 0:00")
    chap_txt = "\n".join(f"{ts(s)} {n}" for s, n in chapters)
    desc = md.get("description", "").replace("{chapters}", chap_txt)
    credits = MEDIA_CREDITS(ep)
    if credits:
        desc = desc.replace("{credits}", "Pictures and footage:\n" + "\n".join(credits)) if "{credits}" in desc \
            else desc + "\n\nPictures and footage:\n" + "\n".join(credits)
    else:
        desc = desc.replace("{credits}", "").rstrip()
    tags = md.get("tags", [])
    tag_chars = sum(len(t) for t in tags) + 2 * max(0, len(tags) - 1)
    titles = md.get("titles", [])
    for t in titles:
        if len(t) > 100:
            warn.append(f"title over 100 chars: {t}")
    if tag_chars > 500:
        warn.append(f"tags total {tag_chars} chars (limit 500)")

    doc = [f"# {ep['title']} - upload metadata", "",
           f"Runtime: **{ts(total)}** ({total:.1f}s). Generated by `assets/_kit/render.py`; edit `episode.json`, not this file.", ""]
    if warn:
        doc += ["## Warnings", ""] + [f"- {w}" for w in warn] + [""]
    doc += ["## Title options", ""] + [f"{i + 1}. {t} ({len(t)} chars)" for i, t in enumerate(titles)]
    doc += ["", "## Description", "", "```text", desc.strip(), "```", "",
            f"## Tags ({tag_chars}/500 chars)", "", "```text", ", ".join(tags), "```", ""]
    if md.get("pinned_comment"):
        doc += ["## Pinned comment", "", "```text", md["pinned_comment"].strip(), "```", ""]
    if md.get("hashtags"):
        doc += ["## Hashtags (end of description)", "", " ".join(md["hashtags"]), ""]
    doc += ["## Thumbnails", ""] + [f"- `thumbnail-{n}.png` (1280x720)" for n in ep.get("thumbnails", [])]
    doc += ["", "## Chapters", "", "```text", chap_txt, "```", ""]
    if md.get("upload_settings"):
        doc += ["## Upload settings", ""] + [f"- **{k}:** {v}" for k, v in md["upload_settings"].items()] + [""]
    if md.get("checklist"):
        doc += ["## Before you publish", ""] + [f"- [ ] {c}" for c in md["checklist"]] + [""]
    (out / "metadata.md").write_text("\n".join(doc), encoding="utf-8")

    s = [f"# {ep['title']} - script and shot list", "",
         f"Runtime {ts(total)}. Times come from the rendered timeline.", ""]
    for item, sc in zip(tl, ep["scenes"]):
        s += [f"## {ts(item['start'])} - {sc.get('heading') or sc['id']}  (`{sc['id']}`, {item['dur']:.1f}s)", ""]
        if sc.get("visual"):
            s += [f"**Visual:** {sc['visual']}", ""]
        if sc.get("narration"):
            s += [f"**Voice:** {sc['narration']}", ""]
        if sc.get("on_screen"):
            s += [f"**On screen text:** {sc['on_screen']}", ""]
    (out / "script.md").write_text("\n".join(s), encoding="utf-8")
    (out / "timeline.json").write_text(json.dumps({"total": round(total, 3), "scenes": tl}, indent=2), encoding="utf-8")
    for w in warn:
        print("! " + w)


def build_sync(ep, mod, tl, out):
    """Check on-screen words against the moment the voice says them; writes out/sync.md."""
    if not hasattr(mod, "shot_list"):
        return
    tol = ep.get("sync", {}).get("tolerance", 0.25)
    early = ep.get("sync", {}).get("text_early", 1.0)     # text may lead its word by this much
    late = ep.get("sync", {}).get("text_late", 0.25)      # but may trail it only by this much
    max_wait = ep.get("sync", {}).get("max_wait", 1.2)
    min_shot = ep.get("sync", {}).get("min_shot", 0.8)
    rows, worst, bad, timed, short = [], 0.0, 0, False, 0
    for item, sc in zip(tl, ep["scenes"]):
        words = sc.get("_words") or []
        timed = timed or bool(words)
        shots = mod.shot_list(sc, item["dur"])
        item["shots"] = [{"start": round(item["start"] + s["start"], 3), "type": s["type"], "from": s["from"],
                          **({"max_wait": s["max_wait"]} if "max_wait" in s else {}),
                          "punches": [round(item["start"] + p, 3) for p in s.get("punches", [])],
                          "keys": [{"word": k["word"], "at": round(item["start"] + k["at"], 3)} for k in s["keys"]]}
                         for s in shots]
        for s, nxt in zip(shots, shots[1:] + [None]):
            length = (nxt["start"] if nxt else item["dur"]) - s["start"]
            if length < min_shot:
                print(f"! {sc['id']}: {s['type']} shot at {item['start'] + s['start']:.2f} s lasts only "
                      f"{length:.2f} s (min_shot {min_shot:.2f})")
                short += 1
            for key in s["keys"] if words else []:
                at = item["start"] + key["at"]
                k = align.find(words, key["word"], s["from"])
                if k is None:
                    rows.append(f"| {at:.2f} | {s['type']} | {key['word']} | never said | | |")
                    bad += 1
                    continue
                d = key["at"] - words[k]["start"]
                flag = "ok" if -early <= d <= late else ("early" if d < 0 else "late")
                worst = max(worst, max(0.0, -d - early, d - late))
                wait = key["at"] - s["start"]
                if flag == "ok" and s["type"] in ("bigtext", "title") and wait > s.get("max_wait", max_wait):
                    flag = f"shot waits {wait:.1f} s for it"     # half a title sits on screen too long
                bad += flag != "ok"
                rows.append(f"| {at:.2f} | {s['type']} | {key['word']} | "
                            f"{item['start'] + words[k]['start']:.2f} | {d:+.2f} | {flag} |")
    if not timed:
        print("! sync: no word timings (pip install onnx-asr); on-screen words were not checked")
        return
    head = ["# Sync check", "", f"On-screen words against the moment the voice says them "
            f"(allowed: up to {early:.2f} s before the word, {late:.2f} s after; negative = text appears before "
            "the word).", "",
            "| On screen at (s) | Shot | Word | Spoken at (s) | Text minus voice | |", "|---|---|---|---|---|---|"]
    (out / "sync.md").write_text("\n".join(head + rows) + "\n", encoding="utf-8")
    print(f"- sync: {len(rows)} on-screen words checked, worst miss {worst:.2f} s, {bad} outside -{early:.2f}/+{late:.2f} s, "
          f"{short} shot(s) shorter than {min_shot:.2f} s (out/sync.md)")


def scene_bg(mod, sc, ss, scale):
    cv = Canvas(W, H, ss, color=getattr(mod, "BG", (0, 0, 0)), scale=scale)
    if hasattr(mod, "background"):
        mod.background(sc, cv)
    return cv.img


def render_frame(mod, sc, t, dur, ss, scale, bg, fade_img):
    if hasattr(mod, "film_frame"):             # film.py: finished pictures straight from the 3D shots
        return mod.film_frame(sc, t, dur, (round(W * scale), round(H * scale)))
    cv = Canvas(W, H, ss, base=bg, scale=scale)
    mod.frame(sc, t, dur, cv)
    img = cv.finish()
    if hasattr(mod, "post"):
        img = mod.post(sc, t, dur, img)
    a = 1.0
    if sc.get("fade_in"):
        a = min(a, t / 0.35)
    if sc.get("fade_out"):
        a = min(a, (dur - t) / 0.35)
    if a < 1:
        img = Image.blend(fade_img, img, max(0.0, a))
    return img


def build_stills(ep, mod, tl, out, scale, ss):
    w, h = round(W * scale), round(H * scale)
    sdir = out / "stills"
    sdir.mkdir(parents=True, exist_ok=True)
    for old in sdir.glob("*.png"):          # clear contents (the folder may be open elsewhere)
        old.unlink()
    fade_img = Image.new("RGB", (w, h), getattr(mod, "BG", (0, 0, 0)))
    for i, (item, sc) in enumerate(zip(tl, ep["scenes"])):
        bg = scene_bg(mod, sc, ss, scale)
        if hasattr(mod, "shot_times") and sc.get("shots"):
            times = mod.shot_times(sc, item["dur"])
        else:
            times = [item["dur"] * f for f in sc.get("stills", [0.2, 0.55, 0.92])]
        for k, t in enumerate(times):
            render_frame(mod, sc, t, item["dur"], ss, scale, bg, fade_img).save(
                sdir / f"{i:02d}-{sc['id']}-{k}.png")
    print(f"- stills in {sdir}")


def loudnorm_filter(ffmpeg, wav, target=-14.0):
    """Two-pass EBU R128: measure the mix, then normalise linearly to the target."""
    base = f"loudnorm=I={target}:TP=-1.5:LRA=11"
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(wav), "-af", base + ":print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    try:
        m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
        return (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    except (ValueError, KeyError):
        return base


def build_video(ep, mod, tl, total, wav, out, scale, ss, fps, name):
    w, h = round(W * scale), round(H * scale)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        sys.exit("ffmpeg not found on PATH")
    path = out / name
    cmd = [ffmpeg, "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-i", str(wav),
           "-c:v", "libx264", "-preset", "medium", "-crf", str(ep.get("crf", 18)), "-pix_fmt", "yuv420p",
           "-af", loudnorm_filter(ffmpeg, wav, (ep.get("mix") or {}).get("lufs", -14.0)), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-movflags", "+faststart", "-shortest", str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    fade_img = Image.new("RGB", (w, h), getattr(mod, "BG", (0, 0, 0)))
    nframes = int(math.ceil(total * fps))
    t0, done = time.time(), 0
    for item, sc in zip(tl, ep["scenes"]):
        bg = scene_bg(mod, sc, ss, scale)
        first = int(math.ceil(item["start"] * fps - 1e-9))
        last = min(nframes, int(math.ceil((item["start"] + item["dur"]) * fps - 1e-9)))
        for fi in range(first, last):
            t = fi / fps - item["start"]
            proc.stdin.write(render_frame(mod, sc, t, item["dur"], ss, scale, bg, fade_img).tobytes())
            done += 1
            if done % (fps * 10) == 0:
                el = time.time() - t0
                print(f"  {done}/{nframes} frames  {el:.0f}s elapsed, ~{el / done * (nframes - done):.0f}s left", flush=True)
    proc.stdin.close()
    if proc.wait() != 0:
        sys.exit("ffmpeg failed")
    print(f"- video: {path}  ({path.stat().st_size / 1e6:.1f} MB, {time.time() - t0:.0f}s)")


def _scene_part(job):
    """One scene as a silent clip, in its own process."""
    ep_dir, sc, dur, first, last, start, size, scale, fps, crf, path = job
    global W, H
    W, H = size
    try:
        import cv2
        cv2.setNumThreads(3)
    except ImportError:
        pass
    mod = load_module(Path(ep_dir))
    w, h = round(W * scale), round(H * scale)
    tmp = path + ".tmp.mp4"
    proc = subprocess.Popen([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-tune", "film", "-crf", str(crf),
                             "-pix_fmt", "yuv420p", "-threads", "3", "-video_track_timescale", "15360", tmp], stdin=subprocess.PIPE)
    for fi in range(first, last):
        proc.stdin.write(mod.film_frame(sc, fi / fps - start, dur, (w, h)).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed on " + path)
    os.replace(tmp, path)
    return path


def shot_parts(ep, ep_dir, mod, tl, total, out, scale, fps):
    """One entry per shot: its frames and the file they are kept in. The name changes when anything in the shot does."""
    import hashlib
    pdir = out / "parts"
    code = hashlib.sha1(b"".join(Path(p).read_bytes() for p in (KIT / "film.py", KIT / "warp.py", ep_dir / "scenes.py"))).hexdigest()
    frame = lambda t: int(math.ceil(round(t * fps, 6) - 1e-9))
    nframes, res = frame(total), []
    for item, sc in zip(tl, ep["scenes"]):
        end = min(nframes, frame(item["start"] + item["dur"]))
        starts = [frame(item["start"])]
        for k, x in enumerate(item["shots"][1:], 1):           # the listed times are rounded: cut where the picture really changes
            f = frame(x["start"]) - 1
            while mod.film.shot_at(sc, f / fps - item["start"], item["dur"])[3] < k:
                f += 1
            starts.append(f)
        starts.append(end)
        rest = {k: v for k, v in sc.items() if k != "shots"}
        when = {k: v for k, v in item.items() if k != "shots"}
        for k, sh in enumerate(sc["shots"]):
            stamp = [json.dumps([rest, when, sh, item["shots"][k]], sort_keys=True, default=str), starts[k], starts[k + 1], scale, fps, ep.get("crf", 18), code]
            d = Path(mod.film.SHOT_DIR) / str(sh.get("shot"))
            stamp += [(f.name, f.stat().st_mtime_ns) for f in sorted(d.glob("*"))] if sh.get("shot") else [sh.get("src")]
            path = pdir / f"{sc['id']}-{k:02d}-{fps}-{hashlib.sha1(repr(stamp).encode()).hexdigest()[:12]}.mp4"
            res.append(dict(scene=sc, item=item, k=k, shot=sh, first=starts[k], last=starts[k + 1], path=path))
    return res


def build_video_parts(ep, ep_dir, mod, tl, total, wav, out, scale, fps, name, workers=3):
    """Every shot is rendered to its own file, several at once, and only again when something in it changed."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    pdir = out / "parts"
    pdir.mkdir(exist_ok=True)
    parts = shot_parts(ep, ep_dir, mod, tl, total, out, scale, fps)
    jobs = [(str(ep_dir), p["scene"], p["item"]["dur"], p["first"], p["last"], p["item"]["start"], (W, H), scale, fps, ep.get("crf", 18), str(p["path"]))
            for p in parts if not p["path"].exists()]
    jobs.sort(key=lambda j: j[3] - j[4])                       # longest first
    t0, todo, done = time.time(), sum(j[4] - j[3] for j in jobs), 0
    print(f"- {len(jobs)} of {len(parts)} shots to render ({todo} frames), {workers} at a time", flush=True)
    if jobs:
        with ProcessPoolExecutor(workers) as ex:
            fut = {ex.submit(_scene_part, j): j for j in jobs}
            for f in as_completed(fut):
                f.result()
                done += fut[f][4] - fut[f][3]
                print(f"  {Path(fut[f][-1]).stem} done, {done}/{todo} frames, {time.time() - t0:.0f}s", flush=True)
    keep = {p["path"].name for p in parts}
    for old in pdir.glob(f"*-{fps}-*.mp4"):
        if old.name not in keep:
            old.unlink()
    lst = pdir / "list.txt"
    lst.write_text("".join(f"file '{p['path'].name}'\nduration {(p['last'] - p['first']) / fps:.6f}\n" for p in parts), encoding="utf-8")
    ffmpeg, path = shutil.which("ffmpeg"), out / name
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", loudnorm_filter(ffmpeg, wav, (ep.get("mix") or {}).get("lufs", -14.0)), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-movflags", "+faststart", "-shortest", str(path)], check=True)
    print(f"- video: {path}  ({path.stat().st_size / 1e6:.1f} MB, {time.time() - t0:.0f}s)")


def build_thumbnails(ep, mod, out):
    if not hasattr(mod, "thumbnail"):
        return
    for name in ep.get("thumbnails", []):
        cv = Canvas(1280, 720, 2, color=getattr(mod, "BG", (0, 0, 0)))
        mod.thumbnail(name, cv)
        img = cv.finish()
        img.save(out / f"thumbnail-{name}.png", optimize=True)
        img.save(out / f"thumbnail-{name}.jpg", quality=92)
    print(f"- thumbnails: {', '.join(ep.get('thumbnails', []))}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", type=Path)
    ap.add_argument("--stills", action="store_true", help="only render review PNGs (fast)")
    ap.add_argument("--mix", action="store_true", help="only voice, timing and sound: writes out/mix.wav")
    ap.add_argument("--rebalance", action="store_true", help="only set the levels again from the saved layers (after changing \"mix\")")
    ap.add_argument("--preview", action="store_true", help="540p 15fps draft video")
    ap.add_argument("--no-tts", action="store_true", help="silent placeholders instead of speech")
    ap.add_argument("--voice", help="Windows voice name, e.g. 'Microsoft Zira Desktop'")
    ap.add_argument("--rate", type=int, help="Windows speech rate -10..10")
    ap.add_argument("--engine", choices=("kokoro", "windows", "chatterbox", "qwen"), help="voice engine (default from episode.json)")
    ap.add_argument("--workers", type=int, default=3, help="scenes rendered at the same time (3D films)")
    args = ap.parse_args()

    ep_dir = args.episode.resolve()
    ep = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    global W, H
    W, H = ep.get("frame", [1920, 1080])
    mod = load_module(ep_dir)
    out = ep_dir / "out"
    out.mkdir(exist_ok=True)

    if args.rebalance:
        s = np.load(out / "stems.npz")
        m = balance(ep, *(s[k] for k in ("voice", "fx", "amb", "music")), **{k: s[k] for k in ("loud", "spans") if k in s})
        m = m[: int(json.loads((out / "timeline.json").read_text(encoding="utf-8"))["total"] * SR)]
        _end(m, s["voice"])
        write_mix(out / "mix.wav", m * (.95 / np.max(np.abs(m))), ep["mix"].get("lufs", -14.0))
        return
    clips = build_voice(ep, ep_dir, out, args)
    tl, total = build_timeline(ep, mod, clips)
    print(f"- timeline: {len(tl)} scenes, {ts(total)}")
    build_sync(ep, mod, tl, out)
    media_warn = []
    global MEDIA_CREDITS
    creds = media_credits(mod, ep, media_warn)
    MEDIA_CREDITS = lambda _ep: creds      # noqa: E731
    for w in media_warn:
        print("! " + w)
    build_docs(ep, tl, total, out)
    build_captions(ep, tl, out)
    build_thumbnails(ep, mod, out)
    if args.stills:
        build_stills(ep, mod, tl, out, 1.0, 1)
        return
    wav = build_audio(ep, mod, tl, total, clips, out)
    if args.mix:
        print(f"- sound: {wav}")
        return
    if hasattr(mod, "film_frame"):
        if args.preview:
            build_video_parts(ep, ep_dir, mod, tl, total, wav, out, 0.5, 15, "preview.mp4", args.workers)
        else:
            build_video_parts(ep, ep_dir, mod, tl, total, wav, out, 1.0, 30, ep.get("file", "video.mp4"), args.workers)
        return
    if args.preview:
        build_video(ep, mod, tl, total, wav, out, 0.5, 1, 15, "preview.mp4")
    else:
        build_video(ep, mod, tl, total, wav, out, 1.0, 2, 30, "video.mp4")


if __name__ == "__main__":
    main()
