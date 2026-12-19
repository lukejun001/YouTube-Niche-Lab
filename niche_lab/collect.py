"""CLI for bounded collection, independent of any LLM provider: python -m niche_lab.collect --help"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from .env import load_env
from .frames import extract
from .market import Market
from .sources import SourceError
from .transcripts import Ledger, collect


def build_parser():
    p = argparse.ArgumentParser(prog="python -m niche_lab.collect")
    sub = p.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("history", help="Paginated upload history for channel IDs")
    h.add_argument("channels", nargs="+")
    h.add_argument("--pages", type=int, default=2)
    h.add_argument("--units", type=int, default=300)
    h.add_argument("--out", default="ephemeral/history.json")

    c = sub.add_parser("comments", help="Public top-level comments for one video")
    c.add_argument("video")
    c.add_argument("--pages", type=int, default=1)
    c.add_argument("--out", help="Default: ephemeral/comments-VIDEO.json (one file per video)")
    c.add_argument("--order", choices=("time", "relevance"), default="relevance")

    t = sub.add_parser("transcripts", help="Resumable, rate-aware transcript queue")
    t.add_argument("videos", nargs="*")
    t.add_argument("--db", default="state/queue.sqlite")
    t.add_argument("--limit", type=int, default=20)
    t.add_argument("--providers", default="fta,apitc")
    t.add_argument(
        "--authorized-export",
        help="Only when you have rights to retain captions; keep outside git (e.g. ephemeral/transcripts, "
        "which research --collected ephemeral reads)",
    )

    f = sub.add_parser("frames", help="Extract frames from an authorized local video file (needs FFmpeg)")
    f.add_argument("source")
    f.add_argument("--out", default="ephemeral/frames")
    f.add_argument("--count", type=int, default=12)
    return p


def run(a):
    if a.cmd == "transcripts":
        with Ledger(a.db) as ledger:
            r = collect(
                ledger,
                a.videos,
                a.limit,
                tuple(a.providers.split(",")),
                os.getenv("CONTENTAPI", ""),
                output=a.authorized_export,
            )
        print(json.dumps(r, indent=2))
        return 0
    if a.cmd == "frames":
        print(json.dumps(extract(a.source, a.out, a.count), indent=2))
        return 0
    m = Market(os.getenv("YOUTUBE_API_KEY") or os.getenv("YOUTUBE_KEY"), unit_budget=getattr(a, "units", 300))
    r = m.channel_history(a.channels, a.pages) if a.cmd == "history" else m.comments(a.video, a.pages, a.order)
    path = Path(a.out or (f"ephemeral/comments-{a.video}.json" if a.cmd == "comments" else "ephemeral/history.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(path),
                "channels": len(r.get("channels", [])),
                "videos": len(r.get("videos", [])),
                "comments": len(r.get("comments", [])),
                "errors": r.get("errors", []),
                "units": m.units,
            }
        )
    )
    return 0


def main(argv=None):
    if argv is None:
        load_env()
    a = build_parser().parse_args(argv)
    try:
        return run(a)
    except FileNotFoundError as exc:
        missing = "FFmpeg/ffprobe not found on PATH" if a.cmd == "frames" else str(exc)
        print(missing, file=sys.stderr)
    except (SourceError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
