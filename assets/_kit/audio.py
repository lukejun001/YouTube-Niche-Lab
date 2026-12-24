"""Audio for the kit: local text-to-speech, procedural music and sound effects.

Nothing here downloads anything or calls a paid service. Narration uses the
Windows built-in speech engine (System.Speech); drop your own recordings into
<episode>/voice/<scene_id>.wav to replace any line.
"""
import json
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

SR = 44100
KIT = os.path.dirname(os.path.abspath(__file__))
if KIT not in sys.path:
    sys.path.insert(0, KIT)


# -- wav io -------------------------------------------------------------------
def read_wav(path):
    with wave.open(str(path), "rb") as w:
        n, sr, ch, sw = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    if sw == 2:
        a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    elif sw == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 4:
        a = np.frombuffer(raw, np.int32).astype(np.float32) / 2 ** 31
    else:
        raise ValueError(f"unsupported sample width in {path}")
    a = a.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        m = int(len(a) * SR / sr)
        a = np.interp(np.arange(m) * sr / SR, np.arange(len(a)), a).astype(np.float32)
    return a


def write_wav(path, a):
    a = np.clip(np.asarray(a, np.float32), -1, 1)            # (samples,) or (samples, 2)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if a.ndim == 1 else a.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def trim(a, thresh=0.008, keep=0.04):
    idx = np.where(np.abs(a) > thresh)[0]
    if len(idx) == 0:
        return a[:0]
    k = int(keep * SR)
    return a[max(0, idx[0] - k): min(len(a), idx[-1] + k)]


# -- text to speech -------------------------------------------------------------
def tts_available():
    return sys.platform == "win32"


def tts_windows(jobs, voice="Microsoft David Desktop", rate=0):
    """jobs: list of {"text": str, "out": path}. Writes 44.1 kHz mono wavs."""
    if not jobs:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump([{"text": j["text"], "out": str(j["out"])} for j in jobs], f)
        jobs_path = f.name
    try:
        subprocess.run([
            "powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", os.path.join(KIT, "tts_windows.ps1"),
            "-Jobs", jobs_path, "-Voice", voice, "-Rate", str(rate),
        ], check=True)
    finally:
        os.unlink(jobs_path)


MODELS = os.path.join(KIT, "models")
KOKORO_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
_kokoro = None


def kokoro_available():
    try:
        import kokoro_onnx  # noqa: F401
    except ImportError:
        return False
    return all(os.path.exists(os.path.join(MODELS, f)) for f in KOKORO_FILES)


def tts_kokoro(jobs, voice="am_michael", speed=0.95, pause=0.32):
    """Natural local neural TTS (Kokoro-82M, Apache-2.0). One sentence at a time with
    breath-length pauses between sentences, which reads far more like a human narrator."""
    global _kokoro
    import re as _re
    from kokoro_onnx import Kokoro
    if _kokoro is None:
        _kokoro = Kokoro(os.path.join(MODELS, KOKORO_FILES[0]), os.path.join(MODELS, KOKORO_FILES[1]))
    lang = "en-gb" if voice.startswith("b") else "en-us"
    for j in jobs:
        parts = [p for p in _re.split(r"(?<=[.!?])\s+", j["text"].strip()) if p]
        out, marks, pos = [], [], 0
        for i, sent in enumerate(parts):
            a, sr = _kokoro.create(sent, voice=voice, speed=speed, lang=lang)
            a = np.asarray(a, np.float32)
            if sr != SR:
                m = int(len(a) * SR / sr)
                a = np.interp(np.arange(m) * sr / SR, np.arange(len(a)), a).astype(np.float32)
            a = trim(a, keep=0.03)
            marks.append({"text": sent, "start": round(pos / SR, 3), "end": round((pos + len(a)) / SR, 3)})
            out.append(a)
            pos += len(a)
            if i < len(parts) - 1:
                # slightly longer pause after questions and short punchy sentences
                p = pause * (1.35 if sent.endswith("?") or len(sent) < 28 else 1.0)
                out.append(np.zeros(int(p * SR), np.float32))
                pos += int(p * SR)
        write_wav(j["out"], np.concatenate(out) if out else np.zeros(SR // 2, np.float32))
        with open(str(j["out"])[:-4] + ".json", "w", encoding="utf-8") as f:
            json.dump(marks, f)


def tts_chatterbox(ep, vdir, targets, cfg):
    """Narration with Chatterbox (narrator.py, own environment): one take per sentence, kept on disk, then
    joined with the pauses written in the script ("read": [{"say", "pause", "ex", "cfg", "seed", "gain", "speed"}])."""
    import hashlib
    import subprocess
    lines, todo = {}, []
    for sc in ep["scenes"]:
        if sc["id"] not in targets:
            continue
        lines[sc["id"]] = []
        for ln in sc["read"]:
            job = {"text": ln["say"], "recipe": cfg["recipe"], "exaggeration": ln.get("ex", cfg.get("exaggeration", .5)),
                   "cfg": ln.get("cfg", cfg.get("cfg", .4)), "temperature": cfg.get("temperature", .7), "seed": ln.get("seed", 7)}
            h = hashlib.sha1(json.dumps(job, sort_keys=True).encode()).hexdigest()[:12]
            job["out"] = os.path.join(str(vdir), "lines", f"{sc['id']}-{h}.wav")
            lines[sc["id"]].append((ln, job))
            if not os.path.exists(job["out"]):
                todo.append(job)
    if todo:
        os.makedirs(os.path.join(str(vdir), "lines"), exist_ok=True)
        jf = os.path.join(str(vdir), "lines", "jobs.json")
        with open(jf, "w", encoding="utf-8") as f:
            json.dump(todo, f)
        print(f"- speaking {len(todo)} line(s) with Chatterbox")
        subprocess.run([os.path.join(KIT, ".venv-tts", "Scripts" if os.name == "nt" else "bin", "python"), "-u",
                        os.path.join(KIT, "narrator.py"), jf], check=True, stderr=subprocess.DEVNULL)
    for sid, out in targets.items():
        parts, marks, pos = [], [], 0
        for ln, job in lines[sid]:
            a, lead, tail = breathe(polish(read_wav(job["out"]), cfg.get("speed", 1.0) * ln.get("speed", 1.0)) * ln.get("gain", 1.0))
            at = max(0, pos - lead)                            # the soft edges overlap the pause, so timing follows the words
            marks.append({"text": ln.get("text", ln["say"]), "start": round((at + lead) / SR, 3), "end": round((at + len(a) - tail) / SR, 3)})
            parts.append((at, a))
            pos = at + len(a) - tail + int(ln.get("pause", cfg.get("pause", .35)) * SR)
        whole = room_tone(max(i + len(a) for i, a in parts))
        for i, a in parts:
            whole[i:i + len(a)] += a
        write_wav(out, whole)
        with open(str(out)[:-4] + ".json", "w", encoding="utf-8") as f:
            json.dump(marks, f)


def breathe(a, lead=.10, tail=.32):
    """Cut a take where the voice really starts and stops (against its own level), and let it in and out softly.
    Returns the take with the samples before the first and after the last word."""
    h = int(.01 * SR)
    e = np.sqrt(np.mean(a[: len(a) // h * h].reshape(-1, h) ** 2, axis=1) + 1e-12)
    on = np.where(e > np.percentile(e, 90) * 10 ** (-34 / 20))[0]
    if not len(on):
        return a, 0, 0
    i, j = on[0] * h, min(len(a), (on[-1] + 1) * h)
    a = np.concatenate([np.zeros(int(lead * SR), np.float32), a, np.zeros(int(tail * SR), np.float32)])
    n0, n1 = int(lead * SR), int(tail * SR)
    out = a[i: j + n0 + n1].copy()
    out[:n0] *= .5 - .5 * np.cos(np.linspace(0, np.pi, n0))
    out[-n1:] *= (.5 + .5 * np.cos(np.linspace(0, np.pi, n1))) ** 1.5
    return out.astype(np.float32), n0, n1


def room_tone(n, level=.00045):
    """The quiet of a treated room, all the way through: a pause between sentences is never digital silence."""
    r = np.random.default_rng(3).standard_normal(n).astype(np.float32)
    r = _movavg(r, 24) - _movavg(r, 700)
    return (r * (level / (np.std(r) + 1e-12))).astype(np.float32)


TONES = {
    # the first chain: warm lows and a strong presence boost. On a voice that is already full and bright it booms and gets hard
    "radio": "highpass=f=65,afftdn=nr=14:nf=-42:tn=1,equalizer=f=140:t=q:w=0.9:g=2.2,equalizer=f=380:t=q:w=1.1:g=-2,"
             "equalizer=f=3600:t=q:w=1.2:g=1.8,highshelf=f=9000:g=2,deesser=i=0.25,"
             "acompressor=threshold=0.09:ratio=3:attack=8:release=140:makeup=1.6",
    # Ming's voices brought to the tone measured on five Fern videos (within about 3 dB in every band from 60 Hz to 16 kHz)
    "documentary": "highpass=f=60,equalizer=f=130:t=q:w=0.8:g=-5,equalizer=f=600:t=q:w=1:g=1.5,equalizer=f=1700:t=q:w=0.8:g=3,"
                   "equalizer=f=4200:t=q:w=1.1:g=-5,highshelf=f=9500:g=9,acompressor=threshold=0.1:ratio=2:attack=12:release=180:makeup=1"}


def polish(a, speed=1.0, tone="radio"):
    """The channel strip a narrator gets: tone and an even level."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        i, o = os.path.join(d, "i.wav"), os.path.join(d, "o.wav")
        write_wav(i, a)
        tempo = f"atempo={speed}," if abs(speed - 1) > .005 else ""
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", i, "-af",
                        tempo + TONES[tone], "-ar", str(SR), "-ac", "1", o], check=True)
        b = read_wav(o)
    r = np.sqrt(np.mean(b[np.abs(b) > .01] ** 2)) if np.any(np.abs(b) > .01) else 1
    return (b * (.12 / r)).astype(np.float32)


def silent_placeholder(text, words_per_sec=2.6):
    secs = max(1.0, len(text.split()) / words_per_sec)
    return np.zeros(int(secs * SR), np.float32)


# -- sound effects ------------------------------------------------------------------
def _t(sec):
    return np.arange(int(sec * SR)) / SR


# Real recordings from the sound database (sounds.py) replace the synthesized versions when any are kept.
_REAL = {"whoosh": "whoosh", "swish": "whoosh", "boom": "impact", "impact": "impact", "riser": "riser",
         "paper": "paper", "pin": "pin", "ping": "ping", "type": "type", "shutter": "shutter", "stamp": "stamp",
         "tick": "tick"}
_REAL_PEAK = {"whoosh": 0.5, "swish": 0.26, "boom": 0.7, "impact": 0.75, "riser": 0.45, "paper": 0.35, "pin": 0.45,
              "ping": 0.22, "type": 0.3, "shutter": 0.4, "stamp": 0.6, "tick": 0.3}
USE_REAL = os.environ.get("KIT_SYNTH_SFX") != "1"


def sfx(kind, n=0):
    """A sound effect as mono float32 at SR. n picks a different take for repeated cues (real recordings only)."""
    if USE_REAL and kind in _REAL:
        try:
            import sounds
            a = sounds.pick(_REAL[kind], n) if sounds.available(_REAL[kind]) else None
        except Exception:  # noqa: BLE001 - a broken database never stops a render
            a = None
        if a is not None and len(a):
            if kind == "boom":                              # felt, not heard: no hiss or crash over the voice
                f = np.fft.rfft(a)
                q = np.fft.rfftfreq(len(a), 1 / SR)
                a = np.fft.irfft(f / np.sqrt(1 + (q / 420.0) ** 4), len(a)).astype(np.float32)
            return (a / (np.max(np.abs(a)) or 1) * _REAL_PEAK[kind]).astype(np.float32)
    return _synth_sfx(kind)


def _synth_sfx(kind):
    if kind == "tick":
        t = _t(0.06)
        return (np.sin(2 * np.pi * 1900 * t) * np.exp(-t * 80) * 0.35).astype(np.float32)
    if kind == "go":
        t = _t(0.5)
        return ((np.sin(2 * np.pi * 1320 * t) + 0.3 * np.sin(2 * np.pi * 2640 * t))
                * np.exp(-t * 7) * 0.32).astype(np.float32)
    if kind == "ding":
        t = _t(1.4)
        return ((np.sin(2 * np.pi * 1046.5 * t) + 0.5 * np.sin(2 * np.pi * 2093 * t)
                 + 0.2 * np.sin(2 * np.pi * 3136 * t)) * np.exp(-t * 3.5) * 0.22).astype(np.float32)
    if kind == "pop":
        t = _t(0.14)
        f = 900 * np.exp(-t * 18) + 250
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 28) * 0.35).astype(np.float32)
    if kind == "boom":
        t = _t(2.2)
        rng = np.random.default_rng(3)
        n = np.convolve(rng.standard_normal(len(t)), np.ones(200) / 200, mode="same")
        f = 38 + 30 * np.exp(-t * 6)
        body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2)
        return ((body * 0.6 + n * 2.5 * np.exp(-t * 5)) * 0.55).astype(np.float32)
    if kind == "swish":
        return (_synth_sfx("whoosh") * 0.35).astype(np.float32)
    if kind == "whoosh":
        t = _t(0.55)
        rng = np.random.default_rng(7)
        n = rng.standard_normal(len(t))
        k = 60
        n = np.convolve(n, np.ones(k) / k, mode="same")
        return (n * np.sin(np.pi * t / t[-1]) ** 2 * 0.9).astype(np.float32)
    if kind in _EXTRA:
        a = _room(_EXTRA[kind](), _ROOMS.get(kind, 0.25))
        return (a / (np.max(np.abs(a)) or 1) * _PEAKS.get(kind, 0.55)).astype(np.float32)
    raise ValueError(kind)


# -- richer effects (procedural, no sample files) -------------------------------------
def _noise(sec, seed):
    return np.random.default_rng(seed).standard_normal(int(sec * SR)).astype(np.float32)


def _lp(a, k):
    """Cheap low-pass: moving average over k samples."""
    return _movavg(a, k) if k > 1 else a


def _hp(a, k):
    return a - _lp(a, k)


def _room(a, size=0.25, mix=0.22, seed=5):
    """Small-room reverb: convolve with a decaying noise tail (FFT), mixed under the dry sound."""
    if size <= 0:
        return a.astype(np.float32)
    ir = _noise(size, seed) * np.exp(-np.arange(int(size * SR)) / SR * (6.0 / size))
    ir = _lp(ir, 8)
    n = len(a) + len(ir)
    wet = np.fft.irfft(np.fft.rfft(a, n) * np.fft.rfft(ir, n), n)[:n]
    wet /= (np.max(np.abs(wet)) or 1)
    out = np.zeros(n, np.float32)
    out[: len(a)] += a
    out += wet.astype(np.float32) * mix * (np.max(np.abs(a)) or 1)
    return out


def _paper():
    t = _t(0.45)
    n = _hp(_noise(0.45, 21), 6)
    crinkle = (np.random.default_rng(22).random(len(t)) > 0.995).astype(np.float32)
    crinkle = np.convolve(crinkle, np.exp(-np.arange(300) / 40), mode="same")
    env = np.sin(np.pi * np.clip(t / 0.45, 0, 1)) ** 1.5
    return (n * env * 0.25 + crinkle * _noise(0.45, 23) * 0.4) * 0.6


def _pin():
    t = _t(0.18)
    click = _hp(_noise(0.18, 31), 3) * np.exp(-t * 90)
    body = np.sin(2 * np.pi * 220 * t) * np.exp(-t * 40)
    return (click * 0.6 + body * 0.35) * 0.7


def _ping():
    t = _t(1.2)
    f = 1568
    return ((np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2.01 * f * t)) * np.exp(-t * 4.5)
            * (1 - np.exp(-t * 400)) * 0.16)


def _type():
    t = _t(0.09)
    return (_hp(_noise(0.09, 41), 2) * np.exp(-t * 120) * 0.5 + np.sin(2 * np.pi * 900 * t) * np.exp(-t * 90) * 0.2)


def _shutter():
    a = np.zeros(int(0.25 * SR), np.float32)
    for at, g in ((0.0, 1.0), (0.07, 0.7)):
        t = _t(0.06)
        c = _hp(_noise(0.06, int(at * 100) + 51), 3) * np.exp(-t * 110) * g
        i = int(at * SR)
        a[i:i + len(c)] += c[: len(a) - i]
    return a * 0.55


def _riser():
    t = _t(1.4)
    n = _noise(1.4, 61)
    bright = _hp(n, 4)
    f = 110 * 2 ** (t / 1.4 * 1.5)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.25
    env = (t / 1.4) ** 2.2
    return (bright * 0.5 + tone) * env * 0.6


def _impact():
    t = _t(2.6)
    sub = np.sin(2 * np.pi * np.cumsum(34 + 50 * np.exp(-t * 9)) / SR) * np.exp(-t * 1.7)
    crack = _hp(_noise(2.6, 71), 3) * np.exp(-t * 30)
    rumble = _lp(_noise(2.6, 72), 300) * 6 * np.exp(-t * 2.5)
    return (sub * 0.75 + crack * 0.35 + rumble * 0.4) * 0.6


def _stamp():
    t = _t(0.35)
    return (np.sin(2 * np.pi * np.cumsum(90 + 120 * np.exp(-t * 40)) / SR) * np.exp(-t * 18) * 0.6
            + _lp(_noise(0.35, 81), 20) * 3 * np.exp(-t * 25) * 0.3)


_EXTRA = {"paper": _paper, "pin": _pin, "ping": _ping, "type": _type, "shutter": _shutter,
          "riser": _riser, "impact": _impact, "stamp": _stamp}
_PEAKS = {"ping": 0.22, "type": 0.3, "paper": 0.35, "pin": 0.45, "shutter": 0.4, "riser": 0.45,
          "impact": 0.75, "stamp": 0.6}
_ROOMS = {"paper": 0.2, "pin": 0.25, "ping": 0.9, "type": 0.15, "shutter": 0.2, "riser": 0.6,
          "impact": 1.4, "stamp": 0.35}


AMB_RMS = 0.014   # real beds are matched to the RMS of the synthesized ones


def ambience(kind, duration, seed=9):
    """A quiet bed under a scene: wind, sea, room, ship, crowd, rain, fire or none. Real recordings from the sound
    database when kept (looped with crossfades), else synthesized (wind, sea, room only)."""
    n = int(duration * SR)
    t = np.arange(n) / SR
    if USE_REAL and kind:
        try:
            import sounds
            a = sounds.bed(kind, duration, n=seed) if sounds.available(kind) else None
        except Exception:  # noqa: BLE001
            a = None
        if a is not None and len(a):
            a = _hp(a.astype(np.float32), 40)[:n]          # keep rumble out from under the voice
            a = a / (np.sqrt(np.mean(a ** 2)) or 1) * AMB_RMS
            fade = np.minimum(1, t[: len(a)] / 1.0) * np.clip((duration - t[: len(a)]) / 1.0, 0, 1)
            return np.pad(a * fade, (0, n - len(a))).astype(np.float32)
    rng = np.random.default_rng(seed)
    if kind == "wind":
        base = _lp(rng.standard_normal(n).astype(np.float32), 60)
        gust = 0.55 + 0.45 * np.sin(2 * np.pi * 0.09 * t + 1) * np.sin(2 * np.pi * 0.037 * t)
        whistle = _hp(_lp(rng.standard_normal(n).astype(np.float32), 6), 30) * 0.15 * np.clip(gust - 0.6, 0, 1)
        out = base * 4 * gust + whistle
    elif kind == "sea":
        base = _lp(rng.standard_normal(n).astype(np.float32), 25)
        swell = 0.35 + 0.65 * np.clip(np.sin(2 * np.pi * 0.11 * t), 0, 1) ** 2
        out = base * 3 * swell
    elif kind == "room":
        out = _lp(rng.standard_normal(n).astype(np.float32), 200) * 8
    else:
        return np.zeros(n, np.float32)
    out = out / (np.max(np.abs(out)) or 1) * 0.05
    fade = np.minimum(1, t / 1.0) * np.clip((duration - t) / 1.0, 0, 1)
    return (out * fade).astype(np.float32)


_SRC = {}


def recording(rid):
    """One catalogue recording as mono at SR (streamed on demand, kept in memory for this mix)."""
    if rid not in _SRC:
        import soundfile as sf
        import sounds
        a, sr = sf.read(str(sounds.audio_path(rid)), dtype="float32", always_2d=True, frames=48000 * 90)
        a = a.mean(1)
        if sr != SR:
            a = np.interp(np.arange(int(len(a) * SR / sr)) * sr / SR, np.arange(len(a)), a).astype(np.float32)
        _SRC[rid] = a
    return _SRC[rid]


def fetch_all(rids):
    from concurrent.futures import ThreadPoolExecutor
    import sounds
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(sounds.audio_path, sorted(set(rids))))


def tame(x, limit, ms=60):
    """Hold the peaks of a layer under `limit` with a gain that moves smoothly (no distortion)."""
    k = 64
    r = max(1, int(ms / 1000 * SR / k / 2))
    pk = np.abs(np.pad(x, (0, -len(x) % k))).reshape(-1, k).max(1)
    g = np.pad(np.minimum(1, limit / np.maximum(pk, 1e-6)), 2 * r, constant_values=1)
    low = np.lib.stride_tricks.sliding_window_view(g, 2 * r + 1).min(1)            # down before the peak comes, and held
    g = np.convolve(low, np.ones(2 * r + 1) / (2 * r + 1), "valid")
    return x * np.interp(np.arange(len(x)), np.arange(len(g)) * k + k / 2, g).astype(np.float32)


def calm(a, over=4.0):
    """Turn down needle-sharp ticks (a crackling fire, the taps of a pen) that stand far above the sound around them: with
    nothing on screen to explain them they are heard as faults in the recording."""
    k = 32
    b = np.abs(np.pad(a, (0, -len(a) % k))).reshape(-1, k).max(1)
    r = int(.03 * SR / k)
    near = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(b, r, mode="reflect"), 2 * r + 1), 1)
    g = np.minimum(1, over * (near + 1e-5) / np.maximum(b, 1e-6))
    low = np.lib.stride_tricks.sliding_window_view(np.pad(g, 3, constant_values=1), 7).min(1)
    g = np.convolve(np.pad(low, 2, mode="edge"), np.ones(5) / 5, "valid")
    return a * np.interp(np.arange(len(a)), np.arange(len(g)) * k + k / 2, g).astype(np.float32)


def place(total, beds, hits, calmed=()):
    """The sound of the places on screen. beds: [(start, end, rid, level)] fade across the cuts;
    hits: [(time, rid, level, from_second, length)] are single sounds. Levels are relative to the narrator (1 = as loud).
    calmed: recordings whose sharp ticks are turned down."""
    n = int(total * SR) + SR
    out = np.zeros(n, np.float32)
    fetch_all([b[2] for b in beds] + [h[1] for h in hits])
    for k, (t0, t1, rid, lv) in enumerate(beds):
        a = _hp(recording(rid), 60)
        a = a[int(.4 * SR):] if len(a) > 4 * SR else a
        fade = .35
        m = int((t1 - t0 + 2 * fade) * SR)
        x = min(int(.8 * SR), len(a) // 3)
        o = int((k * .618 % 1) * max(0, len(a) - m))
        b = a[o:o + m].copy()
        while len(b) < m:                                      # loop with a crossfade
            r = np.linspace(0, 1, x, dtype=np.float32)
            nxt = a.copy()
            nxt[:x] = nxt[:x] * r + b[-x:] * (1 - r)
            b = np.concatenate([b[:-x], nxt])
        b = calm(b[:m]) if rid in calmed else b[:m]
        h = SR // 10                                           # level by the typical moment, so one clank does not set it
        q = np.sqrt(np.mean(b[: len(b) // h * h].reshape(-1, h) ** 2, 1))
        lim = .32 * lv
        b = tame(b / (np.median(q) + 1e-6) * .12 * lv, lim)      # turned down, not squashed: squashing made loud moments crackle
        f = min(int(2 * fade * SR), len(b) // 2)
        if f < 1:
            continue
        r = np.sin(np.linspace(0, np.pi / 2, f)) ** 2
        b[:f] *= r
        b[-f:] *= r[::-1]
        i = int((t0 - fade) * SR)
        if i < 0:
            b, i = b[-i:], 0
        b = b[: n - i]
        out[i:i + len(b)] += b
    for t, rid, lv, frm, ln in hits:
        a = recording(rid)[int(frm * SR):int((frm + ln) * SR)].copy()
        if not len(a):
            continue
        a = calm(a) if rid in calmed else a
        a = _hp(a, 45) / (np.max(np.abs(a)) or 1) * .55 * lv
        f = min(len(a) // 3, int(.25 * SR))
        a[-f:] *= np.linspace(1, 0, f)
        g = min(len(a) // 4, int(.01 * SR))
        a[:g] *= np.linspace(0, 1, g)
        i = max(0, int(t * SR))
        a = a[: n - i]
        out[i:i + len(a)] += a
    return out


def music_automation(m, cues):
    """Shape the music around story beats. cues: [(seconds, kind)], kind is
    "drop" (music falls away over the 0.8 s before this moment, then comes back on it) or
    "lift" (a short swell into this moment)."""
    g = np.ones(len(m), np.float32)
    for at, kind in cues:
        i = int(at * SR)
        if kind == "drop":
            a, b = max(0, i - int(0.8 * SR)), i
            ramp = np.linspace(1, 0.08, max(1, int(0.15 * SR)))
            g[a:a + len(ramp)] = np.minimum(g[a:a + len(ramp)], ramp[: len(g[a:a + len(ramp)])])
            g[a + len(ramp):b] = np.minimum(g[a + len(ramp):b], 0.08)
        elif kind == "lift":
            a = max(0, i - int(1.0 * SR))
            sw = 1 + 0.5 * np.linspace(0, 1, i - a) ** 2
            g[a:i] *= sw[: len(g[a:i])]
    return (m * g).astype(np.float32)


# -- music --------------------------------------------------------------------------
def _midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def music_dark(duration, bpm=64, seed=2):
    """Tense documentary bed: D minor drone, slow pulse, sparse high notes."""
    n = int(duration * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    out = np.zeros(n, np.float32)
    # drone with slow movement
    # lighter low end than before: the reference channel's beds are broadband, not a bass drone
    for m, amp in ((38, 0.22), (45, 0.2), (50, 0.22), (53, 0.14), (57, 0.08)):
        f = _midi(m)
        lfo = 1 + 0.004 * np.sin(2 * np.pi * 0.07 * t + m)
        out += amp * np.sin(2 * np.pi * f * lfo * t) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.05 * t + m))
    # chord colour every 8 beats: Dm, Bb, F, C (upper voices)
    beat = 60.0 / bpm
    prog = [[62, 65, 69], [58, 62, 65], [60, 65, 69], [60, 64, 67]]
    seg = int(8 * beat * SR)
    for ci, i0 in enumerate(range(0, n, seg)):
        st = _t(8 * beat + 1.5)
        env = np.minimum(1, st / 1.5) * np.clip((8 * beat + 1.5 - st) / 1.5, 0, 1)
        pad = sum(np.sin(2 * np.pi * _midi(m) * st) + 0.3 * np.sin(2 * np.pi * 2 * _midi(m) * st)
                  for m in prog[ci % 4]) * env * 0.12
        j = min(n, i0 + len(pad))
        out[i0:j] += pad[: j - i0]
    # heartbeat-like pulse
    for i0 in range(0, n, int(beat * SR)):
        pt = _t(0.35)
        k = np.sin(2 * np.pi * (55 + 40 * np.exp(-pt * 30)) * pt) * np.exp(-pt * 12) * 0.22
        j = min(n, i0 + len(k))
        out[i0:j] += k[: j - i0]
    # sparse high notes
    for i0 in range(int(2 * beat * SR), n, int(2 * beat * SR)):
        if rng.random() < 0.45:
            m = rng.choice([74, 77, 81, 86])
            pt = _t(2.5)
            pl = np.sin(2 * np.pi * _midi(m) * pt) * np.exp(-pt * 1.8) * 0.1
            j = min(n, i0 + len(pl))
            out[i0:j] += pl[: j - i0]
    # "air": band-limited noise that swells slowly, so the bed has texture in the mids and highs
    air = _hp(_lp(rng.standard_normal(n).astype(np.float32), 12), 120)
    swell = 0.5 + 0.5 * np.sin(2 * np.pi * 0.031 * t) * np.sin(2 * np.pi * 0.013 * t + 1)
    out += air / (np.max(np.abs(air)) or 1) * 0.9 * swell
    out /= np.max(np.abs(out)) or 1
    fade = np.minimum(1, t / 2.0) * np.clip((duration - t) / 3.0, 0, 1)
    return (out * fade).astype(np.float32)


def music_bed(duration, bpm=84, seed=1):
    """Calm, curious loop: Dmaj7 - Bm7 - Gmaj7 - A pad with a soft arpeggio."""
    n = int(duration * SR) + SR
    out = np.zeros(n, np.float32)
    prog = [[62, 66, 69, 73], [59, 62, 66, 69], [55, 59, 62, 66], [57, 61, 64, 69]]
    beat = 60.0 / bpm
    bar = 4 * beat
    rel = 1.2
    ci = 0
    start = 0.0
    while start < duration:
        notes = prog[ci % len(prog)]
        seg = _t(bar + rel)
        env = np.minimum(1, seg / 0.8) * np.clip((bar + rel - seg) / rel, 0, 1)
        pad = np.zeros_like(seg)
        for m in notes:
            f = _midi(m - 12)
            pad += np.sin(2 * np.pi * f * seg) + 0.25 * np.sin(2 * np.pi * 2 * f * seg + 0.3)
        pad += 0.8 * np.sin(2 * np.pi * _midi(notes[0] - 24) * seg)
        pad *= env * 0.05
        # arpeggio: eighth notes
        arp = np.zeros_like(seg)
        order = [0, 1, 2, 3, 2, 1, 3, 2]
        for k in range(8):
            t0 = k * beat / 2
            m = notes[order[k]] + 12
            i0 = int(t0 * SR)
            pt = _t(0.9)
            pl = (np.sin(2 * np.pi * _midi(m) * pt) + 0.3 * np.sin(2 * np.pi * 2 * _midi(m) * pt)) \
                * np.exp(-pt * 5) * 0.06
            j = min(len(arp), i0 + len(pl))
            arp[i0:j] += pl[: j - i0]
        i = int(start * SR)
        j = min(n, i + len(seg))
        out[i:j] += (pad + arp)[: j - i]
        ci += 1
        start += bar
    out = out[: int(duration * SR)]
    peak = np.max(np.abs(out)) or 1
    out = out / peak
    fade_in = np.minimum(1, _t(duration)[: len(out)] / 1.5)
    fade_out = np.clip((duration - _t(duration)[: len(out)]) / 2.5, 0, 1)
    return (out * fade_in * fade_out).astype(np.float32)


def _movavg(x, k):
    """Centred moving average in O(n) (cumulative sum); np.convolve with a long kernel is O(n*k)."""
    if k <= 1:
        return x.astype(np.float32)
    c = np.cumsum(np.concatenate([[0.0], x.astype(np.float64)]))
    half = k // 2
    idx = np.arange(len(x))
    lo = np.clip(idx - half, 0, len(x))
    hi = np.clip(idx - half + k, 0, len(x))
    return ((c[hi] - c[lo]) / np.maximum(hi - lo, 1)).astype(np.float32)


def duck_gain(voice, base=0.16, ducked=0.055, win=0.25):
    k = int(win * SR)
    env = _movavg(np.abs(voice), k)
    on = np.clip(env * 40, 0, 1)
    # smooth the gain itself so it never pumps
    on = _movavg(on, k)
    return base - (base - ducked) * on
