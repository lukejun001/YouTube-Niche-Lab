"""Check a finished video: do the captions and on-screen words line up with what the voice actually says?

    python assets/_kit/sync.py assets/micro-history                 # listens to out/video.mp4
    python assets/_kit/sync.py assets/micro-history --media out/mix.wav --tolerance 0.2

It transcribes the finished audio again (music and effects included) with the local speech model, matches
the words to the script, and compares them with out/captions.srt and the shot starts in out/timeline.json.
Writes out/sync-final.md. Exits with status 1 if anything is outside the tolerance, so it can gate a release.
Shot times come from timeline.json, so render the video and the timeline in the same run.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align  # noqa: E402


def srt_cues(path):
    cues = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue
        a, b = lines[1].split(" --> ")
        cues.append({"start": _sec(a), "end": _sec(b), "text": " ".join(lines[2:])})
    return cues


def _sec(s):
    h, m, rest = s.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(rest.replace(",", "."))


def heard_words(media):
    if media.suffix.lower() == ".wav":
        return align.words(media, cache=False)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-i", str(media), "-vn",
                        "-ac", "1", "-ar", "16000", str(wav)], check=True)
        return align.words(wav, cache=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", type=Path)
    ap.add_argument("--media", default="out/video.mp4", help="file to listen to, relative to the episode")
    ap.add_argument("--tolerance", type=float, help="seconds (default: episode sync.tolerance or 0.25)")
    args = ap.parse_args()
    if not align.available():
        sys.exit("needs the speech model: pip install onnx-asr")
    ep_dir = args.episode.resolve()
    ep = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    tol = args.tolerance if args.tolerance is not None else ep.get("sync", {}).get("tolerance", 0.25)
    max_wait = ep.get("sync", {}).get("max_wait", 1.2)
    text_early = ep.get("sync", {}).get("text_early", 1.0)
    text_late = ep.get("sync", {}).get("text_late", 0.25)
    out = ep_dir / "out"
    tl = json.loads((out / "timeline.json").read_text(encoding="utf-8"))

    # one script for the whole video; remember where each scene's words begin
    script, offset = [], {}
    for sc in ep["scenes"]:
        offset[sc["id"]] = len(script)
        script += (sc.get("narration") or "").split()
    media = ep_dir / args.media
    stale = (out / "timeline.json").stat().st_mtime > media.stat().st_mtime + 60
    if stale:
        print(f"! timeline.json is newer than {args.media}: the shot checks describe the next render, "
              "not this file (captions and audio are still checked against it)")
    heard = heard_words(media)
    timed = align.align(" ".join(script), heard)
    matched = sum(w["matched"] for w in timed)

    rows, bad, worst, unclear = [], 0, 0.0, 0

    def row(kind, at, what, spoken, d, hold=0.0, waits=None, heard=True, early=None):
        """hold: extra seconds allowed after the word (a caption may stay up a little after its last word).
        heard=False: the model did not hear this word (music, a mumble), so its time is a guess; not judged."""
        nonlocal bad, worst, unclear
        if not heard:
            unclear += 1
            rows.append(f"| {kind} | {at:.2f} | {what} | ~{spoken:.2f} | | not heard clearly, not judged |")
            return
        if early is None:                  # captions: +-tol, plus the hold after the last word
            over = d - hold if d > hold else (d if d < 0 else 0.0)
            ok = abs(over) <= tol
        else:                              # on-screen text: may lead its word by up to `early` s
            over = 0.0 if -early <= d <= text_late else (d - text_late if d > 0 else d + early)
            ok = over == 0.0
        worst = max(worst, abs(over))
        flag = "ok" if ok else ("early" if over < 0 else "late")
        if flag == "ok" and waits:
            flag = f"shot waits {waits:.1f} s for it"
        bad += flag != "ok"
        rows.append(f"| {kind} | {at:.2f} | {what} | {spoken:.2f} | {d:+.2f} | {flag} |")

    # captions: cue k covers the next len(cue words) script words
    k = 0
    for cue in srt_cues(out / "captions.srt"):
        n = len(cue["text"].split())
        if k + n > len(timed):
            break
        first, last = timed[k], timed[k + n - 1]
        row("caption in", cue["start"], " ".join(cue["text"].split()[:4]) + " ...", first["start"],
            cue["start"] - first["start"], heard=first["matched"])
        row("caption out", cue["end"], "... " + " ".join(cue["text"].split()[-3:]), last["end"],
            cue["end"] - last["end"], hold=0.4, heard=last["matched"])
        k += n

    # on-screen words
    missing = []
    for sc in tl["scenes"]:
        for s in sc.get("shots", []):
            for key in s.get("keys", []):
                i = align.find(timed, key["word"], offset[sc["id"]] + s.get("from", 0))
                if i is None:
                    missing.append(f"{key['at']:.2f} s: on-screen {key['word']!r} is never said")
                    bad += 1
                    continue
                wait = key["at"] - s["start"]
                row(f"{s['type']} text", key["at"], key["word"], timed[i]["start"], key["at"] - timed[i]["start"],
                    waits=wait if s["type"] in ("bigtext", "title") and wait > s.get("max_wait", max_wait) else None,
                    heard=timed[i]["matched"], early=text_early)

    md = ["# Sync check of the finished video", "",
          f"Listened to `{args.media}`: {len(heard)} words heard, {matched} of {len(script)} script words matched. "
          f"Captions: tolerance {tol:.2f} s, and a caption may stay up to 0.4 s after its last word. "
          f"On-screen text may lead its word by up to {text_early:.2f} s and trail it by {text_late:.2f} s "
          "(measured on the reference channel). Negative = on screen before the voice says it.", "",
          "| Check | On screen at (s) | What | Spoken at (s) | Difference (s) | |", "|---|---|---|---|---|---|"]
    if stale:
        md[2:2] = [f"**Note:** `timeline.json` is newer than `{args.media}`, so the on-screen text rows describe "
                   "the next render, not this file. Caption rows are still valid for it.", ""]
    md += rows
    if missing:
        md += ["", "## Words on screen that the voice never says", ""] + [f"- {m}" for m in missing]
    (out / "sync-final.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{len(rows) - unclear} checks, worst {worst:.2f} s, {bad} outside {tol:.2f} s, {unclear} not heard clearly"
          f"{', ' + str(len(missing)) + ' word(s) never said' if missing else ''}  ->  out/sync-final.md")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
