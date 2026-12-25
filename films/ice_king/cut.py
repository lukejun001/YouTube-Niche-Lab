"""Render The Ice King v10 from the unpacked ice-king-v9 release."""

import argparse
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image
from gpu import Renderer, SIZE
from titles import overlay, credit

from master import master
from subtitles import captions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    folder = args.episode.resolve()
    sys.path.insert(0, str(folder.parent / "_kit"))
    import render_film

    job, ep, tl, mod = render_film.load(folder)
    if ep["frame"] != [1920, 960] or job["frames"] != 5737:
        raise ValueError("Expected The Ice King v9 render pack")
    renderer = Renderer(mod.film)
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    subs = out / "The Ice King v10.srt"
    subs.write_text(captions(ep, tl), encoding="utf-8")
    for sc, item in zip(ep["scenes"], tl):
        sc["_duration"] = item["dur"]

    def frame(n):
        it, sc = next(
            (i, s)
            for i, s in zip(reversed(tl), reversed(ep["scenes"]))
            if i["start"] <= n / 30 + 1e-6
        )
        t = n / 30 - it["start"]
        sh = mod.film.shot_at(sc, t, it["dur"])[0]
        raw = renderer.frame(sc, t, it["dur"], overlay(mod.film, sc, n))
        return credit(raw, sh.get("note"))

    if args.preview:
        times = [
            3,
            10,
            20,
            26,
            38,
            43.9,
            45,
            61,
            68.4,
            80,
            94.7,
            100.6,
            103,
            105,
            116.7,
            125.5,
            138.7,
            141,
            146.9,
            148,
            157.4,
            163,
            169,
            188,
        ]
        sheet = Image.new("RGB", (1600, 1200))
        for i, t in enumerate(times):
            pic = Image.frombytes("RGBA", SIZE, frame(round(t * 30))).convert("RGB")
            sheet.paste(pic.resize((400, 200)), (i % 4 * 400, i // 4 * 200))
            if t in (3, 157.4, 188):
                pic.save(out / f"frame-{t}.png")
        sheet.save(out / "preview.jpg", quality=94)
        return

    mix = folder / "render-job" / "mix.flac"
    norm = render_film.render.loudnorm_filter("ffmpeg", mix, ep["mix"]["lufs"])
    video = out / "The Ice King v10.mp4"
    temp = out / "encode.tmp.mp4"
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        "1920x960",
        "-r",
        "30",
        "-i",
        "-",
        "-i",
        str(mix),
        "-i",
        str(subs),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-map",
        "2:s",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-threads",
        "4",
        "-pix_fmt",
        "yuv420p",
        "-af",
        norm,
        "-c:a",
        "aac",
        "-b:a",
        "224k",
        "-ar",
        "48000",
        "-c:s",
        "mov_text",
        "-metadata:s:s:0",
        "language=eng",
        "-metadata",
        "title=The Ice King",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    start = time.monotonic()
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for n in range(job["frames"]):
            proc.stdin.write(frame(n))
            if n % 300 == 0:
                print(n, job["frames"], round(time.monotonic() - start, 1), flush=True)
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Encoding failed")
    render_film.verify(temp, job, ep)
    master(temp, video, job)
    temp.unlink()
    print(video)


if __name__ == "__main__":
    main()
