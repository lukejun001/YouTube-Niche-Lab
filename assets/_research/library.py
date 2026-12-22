"""Kept copies of the videos we study, so a new measurement doesn't mean downloading again.

The user asked (2026-12-21) to keep research videos for easy re-analysis until the kit's documentary quality is
decently better, instead of downloading and deleting each time. Files live in `assets/_research/library/<id>/`
(git-ignored): `media.mp4` (480p with the best audio track, the lab analyzer's downloader), `info.json` (title,
channel, duration, description, when fetched) and, when fetched, `<id>.en-orig.vtt` and `transcript.txt`.

    python assets/_research/library.py fetch <url or id> [...]   # download what isn't kept yet
    python assets/_research/library.py list                      # what is kept, and how much disk it uses
    python assets/_research/library.py purge                     # delete every kept video (when research is done)

From code: `from library import media_for; url, path = media_for("03PJMQ5b2PE")`.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE / "library"
sys.path.insert(0, str(HERE.parents[1]))


def _vid(v):
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", v)
    return m.group(1) if m else v.strip()


def kept(v):
    p = LIB / _vid(v) / "media.mp4"
    return p if p.exists() else None


def _meta(url, folder):
    out = subprocess.run([sys.executable, "-m", "yt_dlp", "--ignore-config", "--skip-download", "--no-warnings",
                          "--dump-single-json", "--", url], capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        return {}
    j = json.loads(out.stdout)
    keep = {k: j.get(k) for k in ("id", "title", "channel", "duration", "upload_date", "description", "view_count")}
    subprocess.run([sys.executable, "-m", "yt_dlp", "--ignore-config", "--skip-download", "--no-warnings",
                    "--write-auto-subs", "--sub-langs", "en-orig", "--sub-format", "vtt",
                    "-o", str(folder / "%(id)s"), "--", url], capture_output=True)
    vtt = next(folder.glob("*.vtt"), None)
    if vtt:
        lines, prev = [], ""
        for line in vtt.read_text(encoding="utf-8").splitlines():
            if "-->" in line or not line.strip() or line.startswith(("WEBVTT", "Kind", "Language")):
                continue
            line = re.sub(r"<[^>]+>", "", line).strip()
            if line != prev:
                lines.append(line)
                prev = line
        (folder / "transcript.txt").write_text(" ".join(lines), encoding="utf-8")
    return keep


def media_for(v, max_mib=200):
    """(canonical url, path to the kept media), downloading it first if it isn't kept yet."""
    from niche_lab.video_sample import canonical_video, download
    url = canonical_video(v)
    vid = _vid(url)
    folder = LIB / vid
    have = kept(vid)
    if have:
        return url, have
    folder.mkdir(parents=True, exist_ok=True)
    got = Path(download(url, folder, max_mib, audio=True))
    target = folder / "media.mp4"
    if got != target:
        got.replace(target)
    info = _meta(url, folder)
    info.update({"url": url, "fetched_at": datetime.now(timezone.utc).isoformat(),
                 "why": "style research with the lab analyzer; kept for re-analysis at the user's request"})
    (folder / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return url, target


def _size(p):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("videos", nargs="+")
    sub.add_parser("list")
    sub.add_parser("purge")
    a = ap.parse_args()
    if a.cmd == "fetch":
        for v in a.videos:
            url, p = media_for(v)
            print(f"{_vid(url)}: {p} ({p.stat().st_size / 2**20:.0f} MiB)", flush=True)
    elif a.cmd == "list":
        total = 0
        for d in sorted(LIB.glob("*/")):
            info = json.loads((d / "info.json").read_text(encoding="utf-8")) if (d / "info.json").exists() else {}
            s = _size(d)
            total += s
            print(f"{d.name}  {s / 2**20:6.0f} MiB  {'media' if (d / 'media.mp4').exists() else 'no media'}  "
                  f"{info.get('channel', '?')}: {info.get('title', '?')}")
        print(f"total {total / 2**30:.2f} GiB")
    elif a.cmd == "purge":
        if LIB.exists():
            shutil.rmtree(LIB)
        print("deleted", LIB)


if __name__ == "__main__":
    main()
