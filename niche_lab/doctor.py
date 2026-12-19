"""Readiness check: which lab features work on this machine, and what to set up next. Never prints key values."""

import importlib.util
import os
import shutil
import sys
import time
from pathlib import Path

from .sources import YouTube, SourceError
from .video_sample import find_deno

RETENTION_DAYS = 30


def _has(module):
    return importlib.util.find_spec(module) is not None


def check(env_path=".env", example=".env.example", init=False, live=False, ephemeral="ephemeral", transport=None):
    lines, notes = [], []
    env_path, example = Path(env_path), Path(example)
    if init and not env_path.exists() and example.is_file():
        env_path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        notes.append(f"Created {env_path} from {example}. Fill in the keys you use; it is git-ignored.")
    yt = os.getenv("YOUTUBE_API_KEY") or os.getenv("YOUTUBE_KEY")
    anthropic_creds = bool(os.getenv("ANTHROPIC_API_KEY")) or shutil.which("ant") is not None
    ff = shutil.which("ffmpeg") and shutil.which("ffprobe")

    py = sys.version.split()[0]
    lines.append(("Python 3.10+", sys.version_info >= (3, 10), py, f"{py} is too old"))
    lines.append((".env file", env_path.is_file(), "found", "missing: python -m niche_lab doctor --init"))
    lines.append(("YouTube Data API key", bool(yt), "set", "add YOUTUBE_API_KEY to .env"))
    lines.append(("Chatbot connector (MCP SDK)", _has("mcp"), "installed", 'python -m pip install "mcp>=2"'))
    lines.append(("Anthropic SDK (optional)", _has("anthropic"), "installed", "only for paid API reviews; chats are free"))
    lines.append(("Anthropic credentials (optional)", anthropic_creds, "found", "only for paid API reviews and --describe"))
    lines.append(("FFmpeg + ffprobe", bool(ff), "on PATH", "winget install Gyan.FFmpeg"))
    lines.append(("yt-dlp", _has("yt_dlp"), "installed", 'python -m pip install "yt-dlp[default]"'))
    lines.append(("Deno (yt-dlp's JS runtime for YouTube)", find_deno() is not None, "found",
                  "winget install DenoLand.Deno, then open a new terminal (without it YouTube downloads get HTTP 403)"))
    lines.append(("Parakeet speech-to-text (optional)", _has("onnx_asr"), "installed",
                  'python -m pip install "onnx-asr[cpu,hub]" (free, local, fast; captions are tried first)'))
    lines.append(("Groq key (optional)", bool(os.getenv("GROQ_API_KEY")), "set",
                  "free key at console.groq.com: about 2 hours of hosted transcription a day"))
    lines.append(("Cloudflare Workers AI (optional)", bool(os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN")),
                  "set", "free account: CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN, about 3.5 hours a day"))
    lines.append(("Reddit API keys (optional)", bool(os.getenv("REDDIT_CLIENT_ID") and os.getenv("REDDIT_CLIENT_SECRET")),
                  "set", "Reddit requires approved access: request it with Reddit's form, then add REDDIT_CLIENT_ID, "
                  "REDDIT_CLIENT_SECRET, REDDIT_USERNAME"))
    lines.append(("faster-whisper (optional)", _has("faster_whisper"), "installed", "slowest fallback; not needed with Parakeet"))
    lines.append(("ContentAPI key (optional)", bool(os.getenv("CONTENTAPI")), "set", "only needed for the transcript fallback"))

    if live and yt:
        try:
            client = YouTube(yt, **({"transport": transport} if transport else {}))
            r = client.call("videos", {"part": "id", "id": "jNQXAC9IVRw"})  # 1 quota unit
            lines.append(("YouTube key works (1 unit)", bool(r.get("items")), "ok", "unexpected empty response"))
        except SourceError as exc:
            lines.append(("YouTube key works (1 unit)", False, "ok", str(exc)))

    folder = Path(ephemeral)
    if folder.is_dir():
        cutoff = time.time() - RETENTION_DAYS * 86400
        old = [p for p in folder.rglob("*") if p.is_file() and p.stat().st_mtime < cutoff]
        if old:
            notes.append(
                f"{len(old)} files in {folder} are older than {RETENTION_DAYS} days. YouTube API data must be "
                "refreshed or deleted: re-run scout/collect, or delete them."
            )

    ok = {name: passed for name, passed, _, _ in lines}
    media = ok["FFmpeg + ffprobe"] and ok["yt-dlp"] and ok["Deno (yt-dlp's JS runtime for YouTube)"]
    features = [
        ("research (Wikipedia, concepts, report)", True),
        ("scout, collect history/comments", ok["YouTube Data API key"]),
        ("watch sheet", True),
        ("review (paid, Claude)", ok["Anthropic SDK (optional)"] and ok["Anthropic credentials (optional)"]),
        ("frames from authorized local files", ok["FFmpeg + ffprobe"]),
        ("analyze: download, measure, delete", media),
        ("analyze --transcribe (captions first, free)", media),
        ("chatbot connector (MCP chat apps)", ok["Chatbot connector (MCP SDK)"]),
        ("analyze --chat-frames (free, any chatbot)", media),
        ("analyze --describe (paid, Claude)", media and ok["Anthropic SDK (optional)"] and ok["Anthropic credentials (optional)"]),
    ]
    return {"checks": lines, "features": features, "notes": notes}


def render(result):
    out = []
    for name, passed, good, fix in result["checks"]:
        out.append(f"  [{'OK' if passed else '--'}] {name}: {good if passed else fix}")
    out.append("Ready:")
    out += [f"  [{'OK' if ready else '--'}] {name}" for name, ready in result["features"]]
    out += ["Note: " + n for n in result["notes"]]
    return "\n".join(["Checks:"] + out)
