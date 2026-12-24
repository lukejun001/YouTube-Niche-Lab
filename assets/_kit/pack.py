"""Pack a finished episode so another computer only has to draw the pictures.

    python assets/_kit/pack.py assets/micro-history        # after: render.py <episode> --mix

Writes <episode>/render-job/ and <episode>/out/<film>-render.zip with everything the pictures need: the timed
script, the finished sound (FLAC), the rendered 3D views, the lettering already drawn (so no fonts are needed) and
a few finished frames to compare with. render_film.py on the other computer does the rest. Publishing the zip:
gh release create/upload, then put its name, size and SHA-256 in assets/render.json (pack.py prints and writes them).
"""
import hashlib
import json
import math
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
import render  # noqa: E402

FPS = 30


def main():
    ep_dir = Path(sys.argv[1]).resolve()
    ep = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    mod, out, job = render.load_module(ep_dir), ep_dir / "out", ep_dir / "render-job"
    film, size = mod.film, tuple(ep["frame"])
    if job.exists():
        shutil.rmtree(job)
    (job / "text").mkdir(parents=True)

    # timing exactly as the sound was made: the voice files are read back, nothing is spoken again
    class A:
        engine = voice = rate = None
        no_tts = False
    clips = render.build_voice(ep, ep_dir, out, A)
    tl, total = render.build_timeline(ep, mod, clips)
    made = json.loads((out / "timeline.json").read_text(encoding="utf-8"))
    assert abs(made["total"] - total) < .05, "out/mix.wav is older than the script: run render.py --mix first"
    tl = [{**a, "shots": b["shots"]} for a, b in zip(tl, made["scenes"])]

    # lettering, once per different picture
    index, seen, frame = {}, {}, lambda t: int(math.ceil(round(t * FPS, 6) - 1e-9))
    for it, sc in zip(tl, ep["scenes"]):
        for n in range(frame(it["start"]), min(frame(total), frame(it["start"] + it["dur"]))):
            t = n / FPS - it["start"]
            sh, lt, sd, _ = film.shot_at(sc, t, it["dur"])
            T = film.type_layer(sc, sh, t, lt, sd, size, None if sh["type"] == "photo" else film.move_at(sh, lt, sd))
            box = T.im.getbbox() if T.used else None
            if not box:
                continue
            im = T.im.crop(box)
            h = hashlib.sha1(im.tobytes() + repr(im.size).encode()).hexdigest()[:16]
            if h not in seen:
                seen[h] = f"{h}.png"
                im.save(job / "text" / seen[h])
            index[n] = [seen[h], box[0], box[1]]
    (job / "text" / "frames.json").write_text(json.dumps(index), encoding="utf-8")

    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-i", str(out / "mix.wav"), "-c:a", "flac", str(job / "mix.flac")], check=True)
    for f in ("captions.srt", "metadata.md", "voices.txt"):
        if (out / f).exists():
            shutil.copy(out / f, job / f)
    for f in out.glob("thumbnail-*.jpg"):
        shutil.copy(f, job / f.name)

    # finished frames from this computer, one per kind of picture, for the other one to compare itself with
    (job / "check").mkdir()
    checks = []
    for it, sc in list(zip(tl, ep["scenes"]))[::2]:
        n = frame(it["start"] + it["dur"] * .45)
        film.film_frame(sc, n / FPS - it["start"], it["dur"], size).save(job / "check" / f"{n}.png")
        checks.append(n)
    ep = {k: ep[k] for k in ("title", "file", "frame", "crf", "mix", "scenes") if k in ep}
    (job / "job.json").write_text(json.dumps(dict(episode=ep, timeline=tl, total=total, frames=frame(total), check=checks), indent=1), encoding="utf-8")

    used = sorted({sh["shot"] for sc in ep["scenes"] for sh in sc["shots"] if sh.get("shot")})
    files = [p for p in job.rglob("*") if p.is_file()] + [p for s in used for p in (ep_dir / "shots3d" / s).iterdir() if p.is_file()]
    z = out / (Path(ep["file"]).stem + "-render.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(files):
            zf.write(p, p.relative_to(ep_dir).as_posix(), zipfile.ZIP_STORED if p.suffix in (".png", ".jpg", ".flac") else None)
    info = dict(episode=ep_dir.name, zip=z.name, bytes=z.stat().st_size, sha256=hashlib.sha256(z.read_bytes()).hexdigest())
    ref = KIT.parent / "render.json"
    old = json.loads(ref.read_text(encoding="utf-8")) if ref.exists() else {}
    if old.get("url"):
        info["url"] = old["url"].rsplit("/", 1)[0] + "/" + z.name          # a new release needs its own tag here
    ref.write_text(json.dumps({**old, **info}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(seen)} pictures of lettering for {len(index)} frames; {len(files)} files; {info}")


if __name__ == "__main__":
    main()
