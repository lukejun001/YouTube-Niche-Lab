"""Download, analyze, delete: audio and visual evidence about videos, without keeping the videos.

Each video is downloaded into a temporary folder, measured locally with FFmpeg, optionally
transcribed over free routes (YouTube captions first, then Parakeet on this PC, Groq or
Cloudflare free tiers, faster-whisper; see stt.py) and optionally described by Claude from sampled frames
(paid). The folder, with the media and frames, is deleted before the next video starts, also
on errors. Only a small JSON summary per video is kept in ephemeral/analysis/.

--chat-frames is the free alternative to --describe: the video is still deleted, but a dozen small
stills wait in ephemeral/analysis/pending-frames/VIDEO_ID/ until a Claude Code chat has looked at
them and saved its notes with --save-notes, which deletes the stills. Caption exports from
`collect transcripts --authorized-export ephemeral/transcripts` are picked up automatically.

Operator-supplied rights basis is recorded with every result; it is not a legal ruling, and
YouTube's terms are a separate obligation. One video at a time, with a pause between downloads,
no cookies or login, no retries; a rate limit or bot check stops the whole run.

    python -m niche_lab.analyze --from-scout ephemeral --per-concept 2 --rights-basis "..." [--transcribe] [--describe]
    python -m niche_lab.analyze VIDEO_ID [VIDEO_ID ...] --rights-basis "..." --chat-frames
    python -m niche_lab.analyze --pending                       # stills waiting for chat notes
    python -m niche_lab.analyze VIDEO_ID --save-notes notes.json  # store notes, delete the stills
"""

import argparse
import base64
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .env import load_env
from . import stt
from .frames import extract
from .video_sample import BlockedError, DownloadError, canonical_video, download

OPENING_CHARS = 2500
SCENE_THRESHOLD = 0.3
SILENCE_DB = -35
SILENCE_SECONDS = 0.4


def _ffmpeg(args, timeout=600):
    """Run ffmpeg and return its log (stderr), where the analysis filters report."""
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", *args], capture_output=True, text=True, timeout=timeout,
        encoding="utf-8", errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr.strip()[-400:])
    return r.stderr


def probe(media):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(media)],
        capture_output=True, text=True, timeout=60, check=True,
    )
    data = json.loads(r.stdout)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    fps = None
    if "/" in str(video.get("avg_frame_rate", "")):
        num, den = video["avg_frame_rate"].split("/")
        fps = round(int(num) / int(den), 2) if int(den) else None
    return {
        "duration_seconds": round(float(data["format"]["duration"]), 2),
        "width": video.get("width"),
        "height": video.get("height"),
        "fps": fps,
        "has_audio": any(s.get("codec_type") == "audio" for s in data.get("streams", [])),
    }


def parse_cuts(log):
    return [float(x) for x in re.findall(r"pts_time:([0-9.]+)", log)]


def parse_audio(log, duration):
    starts = [float(x) for x in re.findall(r"silence_start: (-?[0-9.]+)", log)]
    lengths = [float(x) for x in re.findall(r"silence_duration: ([0-9.]+)", log)]
    if len(starts) > len(lengths):  # silence running to the end has no end line
        lengths.append(max(duration - starts[-1], 0))
    loud = re.search(r"\bI:\s+(-?[0-9.]+) LUFS", log)
    lra = re.search(r"\bLRA:\s+([0-9.]+) LU", log)
    return {
        "silence_share": round(min(sum(lengths) / duration, 1), 3) if duration else None,
        "silent_gaps": len(starts),
        "integrated_lufs": float(loud.group(1)) if loud else None,
        "loudness_range_lu": float(lra.group(1)) if lra else None,
    }


def measure(media):
    """Pacing and audio measurements of one local media file. Facts about the file, not quality scores."""
    info = probe(media)
    duration = info["duration_seconds"]
    cuts = parse_cuts(
        _ffmpeg(["-i", str(media), "-vf", f"scale=160:-2,select='gt(scene,{SCENE_THRESHOLD})',showinfo", "-an", "-f", "null", "-"])
    )
    bounds = [0.0, *cuts, duration]
    shots = [b - a for a, b in zip(bounds, bounds[1:]) if b > a]
    result = {
        **info,
        "scene_cuts": len(cuts),
        "cuts_per_minute": round(len(cuts) / duration * 60, 1) if duration else None,
        "median_shot_seconds": round(statistics.median(shots), 1) if shots else None,
        "first_cut_seconds": round(cuts[0], 1) if cuts else None,
        "method": f"FFmpeg scene score > {SCENE_THRESHOLD}; silence below {SILENCE_DB} dB for {SILENCE_SECONDS}s+; EBU R128 loudness",
    }
    if info["has_audio"]:
        log = _ffmpeg(
            ["-i", str(media), "-vn", "-af", f"silencedetect=noise={SILENCE_DB}dB:d={SILENCE_SECONDS},ebur128=framelog=quiet", "-f", "null", "-"]
        )
        result.update(parse_audio(log, duration))
    return result


DESCRIBE_SYSTEM = """You describe a YouTube video for a creator researching niches, from evenly spaced frames,
local measurements and (when given) the opening of a machine transcript. You cannot hear the audio: judge audio
only from the measurements and transcript, and say so. Be concrete about what is on screen: footage type
(stock, live action, screen recording, 2D/3D animation, simulation, charts, AI-generated imagery, talking head),
text overlays, visual consistency and production effort. Do not guess view counts, revenue or retention.
Call submit_notes once."""

NOTE_FIELDS = ("hook", "visuals", "audio", "structure", "weakness")
NOTES_TOOL = {
    "name": "submit_notes",
    "description": "Submit structured notes about the video. Call once.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            **{k: {"type": "string"} for k in NOTE_FIELDS},
            "footage_types": {"type": "array", "items": {"type": "string"}},
            "effort": {"type": "string", "enum": ["low", "medium", "high"]},
            "quality": {"type": "integer", "description": "0 poor to 5 excellent"},
            "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        },
        "required": [*NOTE_FIELDS, "footage_types", "effort", "quality", "confidence"],
        "additionalProperties": False,
    },
}
PRICE_PER_MTOK = {"claude-opus-5-5": (4.0, 20.0)}
PENDING = "pending-frames"
LEVELS = ("low", "medium", "high")


def clean_notes(notes):
    """Validate notes against NOTES_TOOL's fields; quality is clamped to 0-5."""
    if not isinstance(notes, dict):
        raise ValueError("Notes must be a JSON object")
    allowed = set(NOTES_TOOL["input_schema"]["properties"])
    extra = set(notes) - allowed
    missing = set(NOTES_TOOL["input_schema"]["required"]) - set(notes)
    if extra or missing:
        raise ValueError(f"Notes fields: missing {sorted(missing)}, unexpected {sorted(extra)}")
    out = {}
    for k in NOTE_FIELDS:
        if not isinstance(notes[k], str):
            raise ValueError(f"{k} must be text")
        out[k] = notes[k].strip()
    if not isinstance(notes["footage_types"], list) or not all(isinstance(x, str) for x in notes["footage_types"]):
        raise ValueError("footage_types must be a list of text")
    out["footage_types"] = [x.strip() for x in notes["footage_types"] if x.strip()]
    for k in ("effort", "confidence"):
        if notes[k] not in LEVELS:
            raise ValueError(f"{k} must be one of {LEVELS}")
        out[k] = notes[k]
    q = notes["quality"]
    if isinstance(q, bool) or not isinstance(q, (int, float)):
        raise ValueError("quality must be a number 0-5")
    out["quality"] = min(max(int(q), 0), 5)
    return out


def describe(frames_dir, frames, context, client=None, model="claude-opus-5-5", effort="medium"):
    """Optional, paid: Claude describes the sampled frames. Returns notes plus token usage."""
    if client is None:
        try:
            import anthropic
        except ImportError:
            raise RuntimeError("--describe needs: python -m pip install anthropic") from None
        client = anthropic.Anthropic()
    content = []
    for f in frames:
        data = base64.standard_b64encode((Path(frames_dir) / f["file"]).read_bytes()).decode("ascii")
        content.append({"type": "text", "text": f"Frame at {f['timestamp_seconds']:.0f}s"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}})
    content.append({"type": "text", "text": "<context>\n" + json.dumps(context, indent=2, ensure_ascii=False) + "\n</context>"})
    response = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        system=DESCRIBE_SYSTEM,
        tools=[NOTES_TOOL],
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    u = response.usage
    usage = {
        "input_tokens": (getattr(u, "input_tokens", 0) or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
        + (getattr(u, "cache_creation_input_tokens", 0) or 0),
        "output_tokens": getattr(u, "output_tokens", 0) or 0,
    }
    if response.stop_reason == "refusal":
        return {"error": "refused", "usage": usage}
    block = next(
        (b for b in response.content if getattr(b, "type", None) == "tool_use" and getattr(b, "name", None) == "submit_notes"),
        None,
    )
    if block is None:
        return {"error": "no notes submitted", "usage": usage}
    notes = dict(block.input)
    if isinstance(notes.get("quality"), (int, float)) and not isinstance(notes.get("quality"), bool):
        notes["quality"] = min(max(int(notes["quality"]), 0), 5)
    else:
        notes["quality"] = None
    notes["source"] = f"AI draft by {response.model} from {len(frames)} frames; verify before relying on it"
    return {"notes": notes, "usage": usage}


def analyze_video(video, out_dir, basis, frames=12, max_mib=150, do_transcribe=False, do_describe=False,
                  context=None, client=None, runner=subprocess.run, model="claude-opus-5-5",
                  chat_frames=False, captions="ephemeral/transcripts", stt_routes=None, max_minutes=20):
    """Download one video to a temporary folder, analyze it, delete the folder, keep only a JSON summary."""
    url = canonical_video(video)
    vid = url.rsplit("=", 1)[1]
    if not basis or not basis.strip():
        raise ValueError("Provide your rights basis for downloading and analyzing (recorded with each result)")
    started = time.monotonic()
    result = {
        "video": vid,
        "url": url,
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "rights_basis": basis,
        "context": context or {},
    }
    if do_describe and chat_frames:
        raise ValueError("Choose --describe (paid API) or --chat-frames (this chat), not both")
    with tempfile.TemporaryDirectory(prefix="niche-analyze-") as d:
        temp = Path(d)
        media = download(url, temp, max_mib, audio=True, runner=runner)
        result["download"] = {"bytes": media.stat().st_size, "seconds": round(time.monotonic() - started, 1)}
        result["measurements"] = measure(media)
        if do_transcribe:
            try:
                result["transcript"] = stt.transcribe(
                    vid, url, media, temp / "speech", routes=stt_routes, exports=captions, max_minutes=max_minutes,
                    runner=runner,
                )
            except stt.RouteBlocked as exc:
                raise BlockedError(str(exc)) from None
        ctx = {
            **(context or {}),
            "measurements": result["measurements"],
            "transcript_opening": (result.get("transcript") or {}).get("opening"),
        }
        if do_describe:
            sampled = extract(media, temp / "frames", frames)
            result["ai_notes"] = describe(temp / "frames", sampled["frames"], ctx, client=client, model=model)
        if chat_frames:
            folder = Path(out_dir) / PENDING / vid
            if folder.exists():
                shutil.rmtree(folder)
            sampled = extract(media, folder, frames)
            manifest = {"video": vid, "url": url, "frames": sampled["frames"], "context": ctx,
                        "notes_fields": NOTES_TOOL["input_schema"]["properties"], "guidance": DESCRIBE_SYSTEM}
            (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            result["chat_frames"] = {"folder": str(folder), "count": len(sampled["frames"]), "status": "awaiting notes"}
    result["media_deleted"] = not temp.exists()
    result["total_seconds"] = round(time.monotonic() - started, 1)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{vid}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def pending(out_dir):
    """Videos whose stills are waiting for chat notes: [{video, folder, frames, age_days}]."""
    root = Path(out_dir) / PENDING
    found = []
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        manifest = folder / "manifest.json"
        if manifest.is_file():
            frames = json.loads(manifest.read_text(encoding="utf-8")).get("frames", [])
            age = (time.time() - manifest.stat().st_mtime) / 86400
            found.append({"video": folder.name, "folder": str(folder), "frames": [str(folder / f["file"]) for f in frames],
                          "age_days": round(age, 1)})
    return found


def save_notes(out_dir, video, notes, author="Claude in a Claude Code chat"):
    """Store chat notes in the video's analysis JSON, then delete its waiting stills."""
    vid = canonical_video(video).rsplit("=", 1)[1]
    path = Path(out_dir) / f"{vid}.json"
    if not path.is_file():
        raise ValueError(f"No analysis for {vid}; run analyze with --chat-frames first")
    result = json.loads(path.read_text(encoding="utf-8"))
    notes = clean_notes(notes)
    folder = Path(out_dir) / PENDING / vid
    count = (result.get("chat_frames") or {}).get("count")
    notes["source"] = f"AI draft by {author} from {count or 'sampled'} frames; verify before relying on it"
    result["ai_notes"] = {"notes": notes}
    if folder.exists():
        shutil.rmtree(folder)
    result["chat_frames"] = {**(result.get("chat_frames") or {}), "status": "notes saved, stills deleted",
                             "stills_deleted": not folder.exists()}
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def run(videos, out_dir, basis, limit=10, pause=20, force=False, log=print, **kwargs):
    """Analyze videos one at a time. Skips finished ones (resumable); a block stops the run."""
    if not 1 <= limit <= 50 or not 0 <= pause <= 600:
        raise ValueError("Use --limit 1-50 and --pause 0-600")
    done, failed, skipped, cost_tokens = [], [], [], {"input_tokens": 0, "output_tokens": 0}
    todo = []
    for v in videos:
        vid = canonical_video(v["video"] if isinstance(v, dict) else v).rsplit("=", 1)[1]
        if not force and (Path(out_dir) / f"{vid}.json").is_file():
            skipped.append(vid)
        else:
            todo.append(v)
    todo = todo[:limit]
    for i, v in enumerate(todo):
        context = v if isinstance(v, dict) else None
        vid = context["video"] if context else v
        if i:
            time.sleep(pause)
        log(f"[{i + 1}/{len(todo)}] {vid}: downloading to a temporary folder ...")
        try:
            r = analyze_video(vid, out_dir, basis, context={k: x for k, x in (context or {}).items() if k != "video"}, **kwargs)
        except BlockedError as exc:
            failed.append({"video": vid, "error": str(exc)})
            log("    stopped: " + str(exc)[:200])
            break
        except (DownloadError, RuntimeError, subprocess.SubprocessError, OSError, ValueError) as exc:
            failed.append({"video": vid, "error": str(exc)[:300]})
            log("    failed: " + str(exc)[:200])
            continue
        m = r["measurements"]
        log(
            f"    {m['duration_seconds']:.0f}s, {m['cuts_per_minute']} cuts/min, silence {m.get('silence_share')}, "
            f"media deleted: {r['media_deleted']}"
            + (f", {r['chat_frames']['count']} stills waiting for chat notes" if r.get("chat_frames") else "")
            + (f", transcript via {r['transcript']['route'].split(':')[0]}" if (r.get("transcript") or {}).get("route") else "")
        )
        usage = (r.get("ai_notes") or {}).get("usage") or {}
        for k in cost_tokens:
            cost_tokens[k] += usage.get(k, 0)
        done.append(vid)
    summary = {"analyzed": done, "failed": failed, "skipped_already_done": skipped, "out": str(out_dir)}
    if any(cost_tokens.values()):
        pin, pout = PRICE_PER_MTOK.get(kwargs.get("model", "claude-opus-5-5"), (None, None))
        summary["claude_usage"] = cost_tokens
        if pin is not None:
            summary["approx_cost_usd"] = round(cost_tokens["input_tokens"] / 1e6 * pin + cost_tokens["output_tokens"] / 1e6 * pout, 3)
    return summary


def from_scout(folder, per_concept=2, only=()):
    from .watch import _scout_reports, shortlist

    return [
        {"video": v["video_id"], "concept_id": v["concept_id"], "title": v["title"], "channel": v["channel"],
         "channel_subscribers": v["channel_subscribers"], "views": v["views"], "published": v["published"],
         "small_channel": v.get("small")}
        for g in shortlist(_scout_reports(folder), per_concept, set(only))
        for v in g["videos"]
    ]


def build_parser():
    p = argparse.ArgumentParser(prog="python -m niche_lab.analyze", description="Download, analyze locally, delete.")
    p.add_argument("videos", nargs="*", help="Video IDs or URLs")
    p.add_argument("--from-scout", help="Pick videos from scout*.json in this folder (small channels first)")
    p.add_argument("--per-concept", type=int, default=2, help="With --from-scout: videos per concept (default 2)")
    p.add_argument("--concept", action="append", default=[], help="With --from-scout: only this concept (repeatable)")
    p.add_argument("--rights-basis", help="Your basis for downloading and analyzing; recorded in each result (required to download)")
    p.add_argument("--out", default="ephemeral/analysis")
    p.add_argument("--limit", type=int, default=10, help="Most videos this run (1-50, default 10)")
    p.add_argument("--pause", type=int, default=20, help="Seconds between downloads (default 20)")
    p.add_argument("--max-mib", type=int, default=150, help="Largest download, MiB (default 150)")
    p.add_argument("--transcribe", action="store_true",
                   help="Free transcript: YouTube captions first, then Parakeet locally, Groq/Cloudflare free tiers, Whisper")
    p.add_argument("--max-minutes", type=int, default=20, help="Most audio minutes a speech model hears (default 20)")
    p.add_argument("--describe", action="store_true", help="Paid: Claude describes 12 sampled frames per video")
    p.add_argument("--chat-frames", action="store_true",
                   help="Free: keep 12 small stills until a Claude Code chat saves notes with --save-notes")
    p.add_argument("--frames", type=int, default=12, help="Frames sampled for --describe or --chat-frames (1-30)")
    p.add_argument("--captions", default="ephemeral/transcripts",
                   help="Folder of caption exports from collect transcripts (used when present)")
    p.add_argument("--pending", action="store_true", help="List videos whose stills wait for chat notes")
    p.add_argument("--save-notes", metavar="NOTES_JSON", help="With one video: store chat notes, delete its stills")
    p.add_argument("--model", default="claude-opus-5-5")
    p.add_argument("--force", action="store_true", help="Re-analyze videos that already have a result")
    return p


def main(argv=None):
    if argv is None:
        load_env()
    a = build_parser().parse_args(argv)
    if not 1 <= a.frames <= 30 or not 10 <= a.max_mib <= 500:
        print("Use --frames 1-30 and --max-mib 10-500", file=sys.stderr)
        return 2
    if a.pending:
        print(json.dumps(pending(a.out), indent=2))
        return 0
    if a.save_notes:
        if len(a.videos) != 1:
            print("--save-notes takes exactly one video", file=sys.stderr)
            return 2
        try:
            notes = json.loads(Path(a.save_notes).read_text(encoding="utf-8"))
            r = save_notes(a.out, a.videos[0], notes)
        except (ValueError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps({"video": r["video"], "chat_frames": r["chat_frames"]}, indent=2))
        return 0
    if not a.rights_basis or not a.rights_basis.strip():
        print("--rights-basis is required to download", file=sys.stderr)
        return 2
    try:
        videos = list(a.videos)
        if a.from_scout:
            videos += from_scout(a.from_scout, a.per_concept, a.concept)
        if not videos:
            print("Give video IDs or --from-scout FOLDER", file=sys.stderr)
            return 2
        summary = run(
            videos, a.out, a.rights_basis, a.limit, a.pause, a.force,
            frames=a.frames, max_mib=a.max_mib, do_transcribe=a.transcribe, do_describe=a.describe, model=a.model,
            chat_frames=a.chat_frames, captions=a.captions, max_minutes=a.max_minutes,
        )
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2))
    if a.chat_frames and summary["analyzed"]:
        print("Stills are waiting: ask Claude Code to look at them (python -m niche_lab.analyze --pending)")
    print("Next: python -m niche_lab research --subjects 0 --concepts --collected ephemeral")
    return 0 if summary["analyzed"] or summary["skipped_already_done"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
