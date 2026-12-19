"""No API charges. Extract actual frames from local media you have rights to process.
Does not download YouTube videos or accept network URLs.
"""

import argparse, json, subprocess, math
from pathlib import Path


def run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=120).stdout


def extract(source, out, count=12):
    source = Path(source).resolve()
    out = Path(out)
    if not source.is_file() or not 1 <= count <= 60:
        raise ValueError("Local file and 1-60 frames required")
    data = json.loads(run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source)]))
    duration = float(data["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid duration")
    out.mkdir(parents=True, exist_ok=True)
    frames = []
    for i in range(count):
        t = duration * (i + 0.5) / count
        name = f"frame-{i+1:02d}.jpg"
        run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-ss",
                str(t),
                "-i",
                str(source),
                "-frames:v",
                "1",
                "-vf",
                "scale=640:-2",
                "-q:v",
                "3",
                str(out / name),
            ]
        )
        if not (out / name).is_file():
            raise RuntimeError("Frame not extracted")
        frames.append({"file": name, "timestamp_seconds": round(t, 3)})
    result = {
        "source": source.name,
        "duration_seconds": duration,
        "frames": frames,
        "note": "requested seek timestamps; actual decoded frame may differ slightly. No semantic classification.",
    }
    (out / "frames.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
