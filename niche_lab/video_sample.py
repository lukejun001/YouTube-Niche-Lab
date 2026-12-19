"""Bounded, opt-in video acquisition for research on authorized media.
No cookies, authentication, proxy rotation, disabled TLS, or access-control workarounds.
Media files are temporary; only the sampled frames and provenance are exported.
"""

import argparse, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from .frames import extract


class DownloadError(RuntimeError):
    pass


def canonical_video(value):
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return "https://www.youtube.com/watch?v=" + value
    u = urlsplit(value)
    if u.scheme != "https" or u.username or u.password or u.port is not None:
        raise ValueError("Expected HTTPS YouTube URL or video ID")
    if u.netloc in ("www.youtube.com", "youtube.com", "m.youtube.com") and u.path == "/watch":
        ids = parse_qs(u.query).get("v", [])
        if len(ids) != 1:
            raise ValueError("Expected one video ID")
        return canonical_video(ids[0]) if re.fullmatch(r"[A-Za-z0-9_-]{11}", ids[0]) else _invalid()
    if u.netloc == "youtu.be" or (
        u.netloc in ("www.youtube.com", "youtube.com", "m.youtube.com") and u.path.startswith("/shorts/")
    ):
        v = u.path.rstrip("/").split("/")[-1]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", v):
            return canonical_video(v)
    raise ValueError("Expected one YouTube video")


def _invalid():
    raise ValueError("Invalid video ID")


class BlockedError(DownloadError):
    """The source refused us (rate limit or bot check). Stop the run; never retry or work around it."""


BLOCK_SIGNS = ("HTTP Error 429", "Sign in to confirm", "confirm you\u2019re not a bot", "confirm you're not a bot")
# yt-dlp needs a supported JavaScript runtime to run YouTube's player code; without one, stream URLs get 403.
RUNTIME_HINT = (
    " yt-dlp needs a supported JavaScript runtime (Deno by default) for YouTube: winget install DenoLand.Deno,"
    " then open a new terminal. Check with: python -m niche_lab doctor"
)


def find_deno():
    """Deno's path. Also finds a winget install that this process's PATH predates, and adds it to PATH
    so yt-dlp (a child process) sees it too."""
    found = shutil.which("deno")
    if found:
        return found
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    for exe in sorted(base.glob("DenoLand.Deno*/deno.exe")) if base.is_dir() else []:
        os.environ["PATH"] = str(exe.parent) + os.pathsep + os.environ.get("PATH", "")
        return str(exe)
    return None


def download(url, folder, max_mib=80, audio=False, runner=subprocess.run):
    """Download one video into `folder` (a temporary directory the caller owns and deletes).

    Low resolution, single video, no live streams, at most one hour, finite size, no retries,
    no cookies or login. With audio, the best audio track is merged in (needs FFmpeg).
    Returns the media path.
    """
    find_deno()
    fmt = "bv*[height<=480]+ba/b[height<=480]" if audio else "bv[height<=480][ext=mp4]/bv[height<=480]/b[height<=480]"
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--ignore-config",
        "--no-playlist",
        "--no-cache-dir",
        "--no-progress",
        "--no-warnings",
        "--retries",
        "0",
        "--fragment-retries",
        "0",
        "--socket-timeout",
        "15",
        "--match-filters",
        "!is_live & duration <= 3600",
        "--max-filesize",
        str(max_mib) + "M",
        "-f",
        fmt,
        *(["--merge-output-format", "mp4"] if audio else []),
        "-o",
        str(Path(folder) / "media.%(ext)s"),
        "--print",
        "after_move:filepath",
        "--",
        url,
    ]
    try:
        r = runner(cmd, capture_output=True, text=True, timeout=300 if audio else 180)
    except subprocess.TimeoutExpired:
        raise DownloadError("Downloader timed out; no retry") from None
    if r.returncode != 0:
        # Preserve a bounded diagnostic; do not retry or bypass source restrictions.
        err = r.stderr.strip()[-800:]
        if any(sign in err for sign in BLOCK_SIGNS):
            raise BlockedError("Source is rate limiting or asking for a bot check; stopping. " + err)
        if "HTTP Error 403" in err:
            # Every later video would fail the same way: stop instead of sending more refused requests.
            hint = RUNTIME_HINT if "JavaScript runtime" in r.stderr or not find_deno() else ""
            raise BlockedError("Source refused the media (HTTP 403); stopping." + hint + " " + err)
        raise DownloadError("yt-dlp failed: " + err)
    files = [p for p in Path(folder).glob("media.*") if p.is_file() and p.suffix not in (".part", ".ytdl")]
    if len(files) != 1:
        raise DownloadError("No complete media file returned; filter or size limit may have been reached")
    size = files[0].stat().st_size
    if size == 0 or size > max_mib * 1024 * 1024:
        raise DownloadError("Media size outside budget")
    return files[0]


def sample_video(video, out, count=24, basis=None, max_mib=80, runner=subprocess.run):
    url = canonical_video(video)
    if not basis or not basis.strip():
        raise ValueError("Provide documented rights or a lawful basis for this download and processing")
    if not 1 <= count <= 60 or not 1 <= max_mib <= 200:
        raise ValueError("Invalid frame or size bound")
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Use a new or empty output directory")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="niche-video-") as d:
        media = download(url, d, max_mib, audio=False, runner=runner)
        size = media.stat().st_size
        downloaded = time.monotonic()
        report = extract(media, out, count)
        report.update(
            source_url=url,
            rights_basis=basis,
            download_bytes=size,
            download_seconds=round(downloaded - started, 2),
            total_seconds=round(time.monotonic() - started, 2),
            media_retained=False,
        )
        (out / "frames.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video")
    p.add_argument("--out", default="ephemeral/video-frames")
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--max-mib", type=int, default=80)
    p.add_argument(
        "--rights-basis", required=True, help="Document your authorization or lawful basis; not a legal determination"
    )
    a = p.parse_args()
    try:
        print(json.dumps(sample_video(a.video, a.out, a.count, a.rights_basis, a.max_mib), indent=2))
    except (ValueError, DownloadError, subprocess.SubprocessError, OSError) as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
