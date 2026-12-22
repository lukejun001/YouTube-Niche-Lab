"""Draw a packed film (see pack.py). Nothing else is needed: no fonts, voices, Blender, sound library or accounts.

    python render_film.py <episode folder>            # everything
    python render_film.py <episode folder> --check    # only compare a few frames with the computer that packed them

Finished shots are kept, so stopping it (or closing the lid) loses at most the shots being drawn. render.sh calls this.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
import render  # noqa: E402

FPS = 30


def load(ep_dir):
    job = json.loads((ep_dir / "render-job" / "job.json").read_text(encoding="utf-8"))
    ep, tl = job["episode"], job["timeline"]
    for sc, it in zip(ep["scenes"], tl):
        sc["_text"], sc["_start"] = str(ep_dir / "render-job" / "text"), it["start"]
    render.W, render.H = ep["frame"]
    return job, ep, tl, render.load_module(ep_dir)


def check(ep_dir, job, ep, tl, mod):
    worst = 0
    for n in job["check"]:
        it, sc = next((i, s) for i, s in zip(reversed(tl), reversed(ep["scenes"])) if i["start"] <= n / FPS + 1e-6)
        a = np.asarray(mod.film_frame(sc, n / FPS - it["start"], it["dur"], tuple(ep["frame"]))).astype(float)
        b = np.asarray(Image.open(ep_dir / "render-job" / "check" / f"{n}.png").convert("RGB")).astype(float)
        d = float(np.abs(a - b).mean())
        worst = max(worst, d)
        print(f"  frame {n}: differs by {d:.2f} of 255", flush=True)
    if worst > 2.5:
        sys.exit("CHECK FAILED: this computer draws the film differently. Nothing was rendered.")
    print("- check passed: this computer draws the same film", flush=True)


def workers():
    """About four cores and 3 GB of memory for each shot drawn at the same time."""
    try:
        gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (AttributeError, ValueError, OSError):
        gb = 8
    return int(max(1, min((os.cpu_count() or 4) // 3, gb // 4)))


def verify(path, job, ep):
    """Read the finished film back: size, frame count, sound."""
    r = subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "null", "-"], capture_output=True, text=True).stderr
    n = int(re.findall(r"frame=\s*(\d+)", r)[-1])
    w, h = ep["frame"]
    if f"{w}x{h}" not in r or "Audio:" not in r or abs(n - job["frames"]) > 2:
        sys.exit(f"RENDER FAILED: the film has {n} frames, expected {job['frames']}")
    return n


def main():
    ep_dir = Path(sys.argv[1]).resolve()
    job, ep, tl, mod = load(ep_dir)
    check(ep_dir, job, ep, tl, mod)
    if "--check" in sys.argv:
        return
    out = ep_dir / "out"
    out.mkdir(exist_ok=True)
    render.build_video_parts(ep, ep_dir, mod, tl, job["total"], ep_dir / "render-job" / "mix.flac", out, 1.0, FPS, ep["file"], workers())
    n = verify(out / ep["file"], job, ep)
    for f in (ep_dir / "render-job").iterdir():
        if f.suffix in (".srt", ".md", ".txt", ".jpg"):
            shutil.copy(f, out / f.name)
    print(f"DONE: {out / ep['file']} ({n} frames)", flush=True)


if __name__ == "__main__":
    main()
