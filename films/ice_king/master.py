"""Add chapter markers without re-encoding and verify the complete v10 master."""

import json
from pathlib import Path
import subprocess
import tempfile


def markers(job):
    scenes = job["episode"]["scenes"]
    timeline = job["timeline"]
    if len(scenes) != len(timeline) or not scenes:
        raise ValueError("Incomplete timeline")
    starts = [round(item["start"] * 1000) for item in timeline] + [round(job["total"] * 1000)]
    if starts[0] or any(a >= b for a, b in zip(starts, starts[1:])):
        raise ValueError("Invalid chapter times")
    meta = [";FFMETADATA1"]
    for sc, start, end in zip(scenes, starts, starts[1:]):
        title = sc["chapter"]
        for char in "\\;#=\n":
            title = title.replace(char, "\\" + char)
        meta.extend(
            ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}", f"title={title}"]
        )
    return "\n".join(meta) + "\n"


def master(source, target, job):
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        meta = Path(d) / "chapters.txt"
        meta.write_text(markers(job), encoding="utf-8")
        output = Path(d) / "master.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(source),
                "-f",
                "ffmetadata",
                "-i",
                str(meta),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-map",
                "0:s:0",
                "-map_metadata",
                "0",
                "-map_chapters",
                "1",
                "-c",
                "copy",
                "-disposition:s:0",
                "0",
                "-movflags",
                "+faststart",
                str(output),
            ],
            check=True,
        )
        info = json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_chapters",
                    "-of",
                    "json",
                    str(output),
                ]
            )
        )
        streams = {s["codec_type"]: s for s in info["streams"]}
        v, a, s = (streams[name] for name in ("video", "audio", "subtitle"))
        if (
            [v["width"], v["height"]] != job["episode"]["frame"]
            or int(v["nb_frames"]) != job["frames"]
            or v["avg_frame_rate"] != "30/1"
            or abs(float(a["duration"]) - float(v["duration"])) > 0.05
            or s["tags"]["language"] != "eng"
            or len(info["chapters"]) != len(job["timeline"])
        ):
            raise ValueError("Master verification failed")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(output),
                "-map",
                "0:v",
                "-map",
                "0:a",
                "-f",
                "null",
                "-",
            ],
            check=True,
        )
        output.replace(target)
