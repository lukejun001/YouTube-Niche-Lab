"""Speech to text over free routes, cheapest and fastest first.

Routes (order from STT_ORDER in .env, default below):
  exports     caption files already saved by `collect transcripts --authorized-export` (no request)
  captions    YouTube's own captions through yt-dlp, subtitles only (one light request, no media)
  parakeet    NVIDIA Parakeet TDT 0.6B v3 on this PC via onnx-asr (free, unlimited, ~10 min audio in under a minute)
  groq        Groq whisper-large-v3-turbo (free key GROQ_API_KEY; about 2 audio hours a day)
  cloudflare  Cloudflare Workers AI whisper-large-v3-turbo (free CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN;
              about 3.5 audio hours a day)
  whisper     faster-whisper on CPU (slowest fallback)

Hosted routes count audio seconds per UTC day in state/stt-usage.json and stop below the free allowance.
A rate limit (HTTP 429) from a hosted route disables that route for the rest of the day; no retries.
"""

import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_ORDER = ("exports", "captions", "parakeet", "groq", "cloudflare", "whisper")
OPENING_CHARS = 2500
# Conservative daily audio-second allowances (official free limits: Groq 7,200 s/day and 100 requests;
# Cloudflare 10,000 neurons/day at 46.63 neurons per audio minute, about 12,800 s).
DAILY_SECONDS = {"groq": 6000, "cloudflare": 10000}
DAILY_REQUESTS = {"groq": 90, "cloudflare": 400}
USAGE_FILE = Path("state/stt-usage.json")
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
CF_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/openai/whisper-large-v3-turbo"


class Unavailable(Exception):
    """This route cannot run here (missing package, key, captions or allowance); try the next one."""


class RouteBlocked(Exception):
    """A source refused us (rate limit or bot check). Callers stop instead of retrying."""


def order():
    raw = os.getenv("STT_ORDER", "")
    chosen = tuple(x.strip() for x in raw.split(",") if x.strip()) or DEFAULT_ORDER
    unknown = [x for x in chosen if x not in DEFAULT_ORDER]
    if unknown:
        raise ValueError(f"Unknown STT_ORDER routes {unknown}; choose from {DEFAULT_ORDER}")
    return chosen


# ---------- shared result shape ----------

def summarize(segments, route, language=None, duration_limit=None):
    """segments: [(start, end, text)] -> the transcript summary stored with each analysis."""
    texts = [t.strip() for _, _, t in segments if t and t.strip()]
    text = " ".join(" ".join(texts).split())
    spoken = sum(max(e - s, 0) for s, e, _ in segments)
    words = len(text.split())
    return {
        "route": route,
        "language": language,
        "words": words,
        "speech_seconds": round(spoken, 1),
        "words_per_spoken_minute": round(words / spoken * 60) if spoken > 0 else None,
        "opening": text[:OPENING_CHARS],
        **({"audio_limited_to_seconds": duration_limit} if duration_limit else {}),
    }


# ---------- captions ----------

_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(\d+):(\d{2}):(\d{2})[.,](\d{3})")


def _secs(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_vtt(text):
    """WebVTT -> [(start, end, text)], with inline tags removed and auto-caption roll-up repeats dropped."""
    cues, seen_tail = [], ""
    for block in re.split(r"\r?\n\r?\n", text):
        lines = block.strip().splitlines()
        stamp = next((i for i, l in enumerate(lines) if _TS.search(l)), None)
        if stamp is None:
            continue
        m = _TS.search(lines[stamp])
        start, end = _secs(*m.groups()[:4]), _secs(*m.groups()[4:])
        for raw in lines[stamp + 1:]:
            line = " ".join(re.sub(r"<[^>]+>", "", raw).replace("&nbsp;", " ").replace("&amp;", "&").split())
            if not line or line == seen_tail:
                continue
            seen_tail = line
            cues.append((start, end, line))
    return cues


def from_export(folder, vid):
    path = Path(folder) / f"{vid}.json" if folder else None
    if not path or not path.is_file():
        raise Unavailable("no caption export")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Unavailable("unreadable caption export") from None
    if isinstance(data.get("segments"), list):
        segs = [(s.get("start", 0), s.get("start", 0) + s.get("duration", 0), s.get("text", ""))
                for s in data["segments"] if isinstance(s, dict)]
    elif isinstance(data.get("text"), str):
        segs = [(0, 0, data["text"])]
    else:
        raise Unavailable("empty caption export")
    if not any(t.strip() for _, _, t in segs):
        raise Unavailable("empty caption export")
    return summarize(segs, "exports: YouTube captions via transcript API", data.get("language"))


def fetch_captions(url, folder, runner=subprocess.run):
    """YouTube's own captions (uploaded first, else automatic) through yt-dlp, without downloading media."""
    folder = Path(folder)
    cmd = [
        sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist", "--no-cache-dir", "--no-progress",
        "--no-warnings", "--retries", "0", "--socket-timeout", "15", "--skip-download",
        "--write-subs", "--write-auto-subs", "--sub-langs", "en,en-US,en-GB,en-orig", "--sub-format", "vtt",
        "-o", str(folder / "captions.%(ext)s"), "--", url,
    ]
    try:
        r = runner(cmd, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        raise Unavailable("caption request timed out") from None
    err = (r.stderr or "")[-600:]
    if "HTTP Error 429" in err or "not a bot" in err or "Sign in to confirm" in err:
        raise RouteBlocked("YouTube is rate limiting caption requests; stopping. " + err)
    files = sorted(folder.glob("captions*.vtt"))
    if not files:
        raise Unavailable("no English captions" + (": " + err.strip()[-200:] if r.returncode else ""))
    # Prefer uploaded captions (en / en-US / en-GB) over the auto-generated original track (en-orig).
    files.sort(key=lambda p: (".en-orig." in p.name, p.name))
    cues = parse_vtt(files[0].read_text(encoding="utf-8", errors="replace"))
    if not cues:
        raise Unavailable("captions were empty")
    return summarize(cues, "captions: YouTube captions (" + files[0].suffixes[-2].strip(".") + ")", "en")


# ---------- audio for speech models ----------

def extract_audio(media, out, kind="wav", max_seconds=None):
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000"]
    if max_seconds:
        args += ["-t", str(max_seconds)]
    args += ["-c:a", "pcm_s16le"] if kind == "wav" else ["-c:a", "libmp3lame", "-b:a", "32k"]
    out = Path(out)
    r = subprocess.run(args + [str(out)], capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not out.is_file():
        raise RuntimeError("Could not extract audio: " + r.stderr.strip()[-300:])
    return out


def audio_seconds(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


# ---------- local Parakeet ----------

_PARAKEET = {}


def parakeet(wav):
    try:
        import onnx_asr
    except ImportError:
        raise Unavailable("onnx-asr not installed") from None
    if "model" not in _PARAKEET:
        # First use downloads the model (int8, a few hundred MB) into the Hugging Face cache.
        model = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", quantization="int8")
        _PARAKEET["model"] = model.with_vad(onnx_asr.load_vad("silero"))
    segs = [(s.start, s.end, s.text) for s in _PARAKEET["model"].recognize(str(wav))]
    if not segs:
        raise Unavailable("no speech found")
    return summarize(segs, "parakeet: NVIDIA Parakeet TDT 0.6B v3 (local)")


# ---------- hosted, with a daily allowance ----------

def _today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _usage(path=None):
    path = Path(path or USAGE_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return data if data.get("day") == _today() else {"day": _today()}


def reserve(route, seconds, path=None):
    """Count audio seconds BEFORE sending; refuse when the day's allowance would be exceeded."""
    path = Path(path or USAGE_FILE)
    data = _usage(path)
    used = data.setdefault(route, {"seconds": 0, "requests": 0, "blocked": False})
    if used["blocked"]:
        raise Unavailable(f"{route} rate limited earlier today")
    if used["seconds"] + seconds > DAILY_SECONDS[route] or used["requests"] + 1 > DAILY_REQUESTS[route]:
        raise Unavailable(f"{route} free allowance for today is used")
    used["seconds"] += seconds
    used["requests"] += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def block(route, path=None):
    path = Path(path or USAGE_FILE)
    data = _usage(path)
    data.setdefault(route, {"seconds": 0, "requests": 0, "blocked": False})["blocked"] = True
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def post(url, body, headers, timeout=300):
    """POST and return (status, json). Network errors return status 0."""
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "NicheLab/0.5", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except (ValueError, OSError):
            return e.code, {}
    except (OSError, ValueError):
        return 0, {}


def multipart(fields, file_field, filename, data, mime):
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _hosted_result(route, status, data, segments, language, usage_path):
    if status == 429:
        block(route, usage_path)
        raise Unavailable(f"{route} rate limited; skipped for the rest of today")
    if status != 200:
        raise Unavailable(f"{route} returned HTTP {status}")
    segs = [(s.get("start", 0), s.get("end", 0), s.get("text", "")) for s in segments or [] if isinstance(s, dict)]
    if not segs and isinstance(data, dict):
        text = data.get("text") or (data.get("result") or {}).get("text") or ""
        segs = [(0, 0, text)] if text.strip() else []
    if not segs:
        raise Unavailable(f"{route} returned no text")
    return segs, language


def groq(mp3, seconds, key=None, transport=post, usage_path=None):
    key = key or os.getenv("GROQ_API_KEY", "")
    if not key:
        raise Unavailable("GROQ_API_KEY not set")
    if Path(mp3).stat().st_size > 24 * 1024 * 1024:
        raise Unavailable("audio over Groq's 25 MB free upload limit")
    reserve("groq", max(seconds, 10), usage_path)
    body, ctype = multipart({"model": "whisper-large-v3-turbo", "response_format": "verbose_json"},
                            "file", "audio.mp3", Path(mp3).read_bytes(), "audio/mpeg")
    status, data = transport(GROQ_URL, body, {"Authorization": "Bearer " + key, "Content-Type": ctype})
    segs, lang = _hosted_result("groq", status, data, (data or {}).get("segments"), (data or {}).get("language"), usage_path)
    return summarize(segs, "groq: whisper-large-v3-turbo (hosted, free tier)", lang)


def cloudflare(mp3, seconds, account=None, token=None, transport=post, usage_path=None):
    account = account or os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
    token = token or os.getenv("CLOUDFLARE_API_TOKEN", "")
    if not account or not token:
        raise Unavailable("CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN not set")
    reserve("cloudflare", seconds, usage_path)
    body = json.dumps({"audio": base64.b64encode(Path(mp3).read_bytes()).decode("ascii")}).encode()
    status, data = transport(CF_URL.format(account=account), body,
                             {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    result = (data or {}).get("result") or {}
    lang = (result.get("transcription_info") or {}).get("language")
    segs, lang = _hosted_result("cloudflare", status, data, result.get("segments"), lang, usage_path)
    return summarize(segs, "cloudflare: whisper-large-v3-turbo (hosted, free tier)", lang)


# ---------- local faster-whisper ----------

def whisper(wav, model_size="base"):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise Unavailable("faster-whisper not installed") from None
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(wav), vad_filter=True)
    segs = [(s.start, s.end, s.text) for s in segments]
    if not segs:
        raise Unavailable("no speech found")
    return summarize(segs, f"whisper: faster-whisper {model_size} (local)", getattr(info, "language", None))


# ---------- the router ----------

def transcribe(vid, url, media, workdir, routes=None, exports="ephemeral/transcripts", max_minutes=20,
               runner=subprocess.run, transport=post, usage_path=None, log=None):
    """Try each route in order; return the first transcript plus what was tried.

    `media` may be None (captions only). Speech models hear at most `max_minutes` of audio.
    A caption rate limit turns the captions route off for the rest of the UTC day (state/stt-usage.json) and
    falls through to local routes, which send nothing to YouTube.
    """
    routes = routes or order()
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    tried, audio = [], {}
    limit = int(max_minutes * 60) if max_minutes else None

    def get_audio(kind):
        if kind not in audio:
            audio[kind] = extract_audio(media, workdir / f"speech.{'wav' if kind == 'wav' else 'mp3'}", kind, limit)
        return audio[kind]

    for route in routes:
        started = time.monotonic()
        try:
            if route == "exports":
                result = from_export(exports, vid)
            elif route == "captions":
                if (_usage(usage_path).get("captions") or {}).get("blocked"):
                    raise Unavailable("YouTube rate limited caption requests earlier today")
                try:
                    result = fetch_captions(url, workdir, runner)
                except RouteBlocked:
                    # Stop asking YouTube for captions today; local routes need no request to YouTube.
                    block("captions", usage_path)
                    raise Unavailable("YouTube rate limited caption requests; captions off for today") from None
            elif media is None:
                raise Unavailable("no media downloaded")
            elif route == "parakeet":
                result = parakeet(get_audio("wav"))
            elif route == "whisper":
                result = whisper(get_audio("wav"))
            else:
                mp3 = get_audio("mp3")
                secs = int(audio_seconds(mp3)) + 1
                result = (groq if route == "groq" else cloudflare)(mp3, secs, transport=transport, usage_path=usage_path)
            if limit and route not in ("exports", "captions"):
                result["audio_limited_to_seconds"] = limit
        except Unavailable as exc:
            tried.append({"route": route, "skipped": str(exc)[:200]})
            continue
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            tried.append({"route": route, "failed": str(exc)[:200]})
            continue
        result["seconds_taken"] = round(time.monotonic() - started, 1)
        result["tried"] = tried
        if log:
            log(f"    transcript from {route} in {result['seconds_taken']}s")
        return result
    return {"route": None, "tried": tried}
