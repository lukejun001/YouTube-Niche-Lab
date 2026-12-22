"""How does a reference channel time its cuts and on-screen text against the narration?

    python assets/_research/fern_sync_study.py VIDEO_ID [...] --rights-basis "..." --strips DIR

For each video, using the lab analyzer's downloader (low resolution, no login, no retries, stops on a bot
check): download into a temporary folder, find the cuts (FFmpeg scene score, as the analyzer does), time
every spoken word with the local speech model (assets/_kit/align.py), measure how cuts sit against words
and sentence boundaries, and save review strips around a sample of cuts for a person or chat to look at.
The media is kept in library/ (see library.py, at the user's request); frames live in a temporary folder. Only aggregate numbers are written
(assets/_research/fern-sync.json); no transcript is kept. Delete the strips after reviewing them.
"""
import argparse
import bisect
import json
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "assets" / "_kit"))
import align  # noqa: E402
from niche_lab.analyze import SCENE_THRESHOLD, _ffmpeg, parse_cuts, probe  # noqa: E402
from niche_lab.video_sample import BlockedError, canonical_video, download  # noqa: E402

OUT = Path(__file__).resolve().parent / "fern-sync.json"


sys.path.insert(0, str(Path(__file__).resolve().parent))
from library import media_for  # noqa: E402

def cuts_of(media):
    log = _ffmpeg(["-i", str(media), "-vf", f"scale=160:-2,select='gt(scene,{SCENE_THRESHOLD})',showinfo",
                   "-an", "-f", "null", "-"])
    return parse_cuts(log)


def words_of(media, tmp):
    wav = tmp / "speech.wav"
    _ffmpeg(["-y", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
    return align.words(wav, cache=False)


def pct(xs, q):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 3) if xs else None


def relate(cuts, words, duration):
    """Where cuts fall relative to spoken words, against a random-time baseline."""
    onsets = [w["start"] for w in words]
    ends = [w["end"] for w in words]
    sent_start = [i for i, w in enumerate(words) if i == 0 or re.search(r"[.!?]$", words[i - 1]["w"])]
    sent_onsets = [words[i]["start"] for i in sent_start]

    def describe(t):
        i = bisect.bisect_left(onsets, t)
        prev_i, next_i = i - 1, i
        to_next = onsets[next_i] - t if next_i < len(onsets) else None
        since_prev = t - onsets[prev_i] if prev_i >= 0 else None
        nearest = min([d for d in (to_next, -since_prev if since_prev is not None else None) if d is not None],
                      key=abs, default=None)
        in_gap = prev_i >= 0 and next_i < len(onsets) and t >= ends[prev_i] and onsets[next_i] - ends[prev_i] >= 0.15
        j = bisect.bisect_left(sent_onsets, t)
        to_sent = sent_onsets[j] - t if j < len(sent_onsets) else None
        from_sent = t - sent_onsets[j - 1] if j > 0 else None
        return {"nearest_onset": nearest, "to_next_onset": to_next, "in_gap": in_gap,
                "to_next_sentence": to_sent, "since_sentence": from_sent}

    speech = [c for c in cuts if onsets and onsets[0] - 1 <= c <= ends[-1] + 1]
    rng = random.Random(7)
    base = [rng.uniform(onsets[0], ends[-1]) for _ in range(4000)] if onsets else []
    d_cut = [describe(c) for c in speech]
    d_base = [describe(t) for t in base]

    def share(ds, f):
        return round(sum(1 for d in ds if f(d)) / len(ds), 3) if ds else None

    near = lambda d: d["nearest_onset"] is not None and abs(d["nearest_onset"]) <= 0.12  # noqa: E731
    tight = lambda d: d["nearest_onset"] is not None and abs(d["nearest_onset"]) <= 0.04  # noqa: E731
    gap = lambda d: d["in_gap"]  # noqa: E731
    at_sent = lambda d: (d["to_next_sentence"] is not None and 0 <= d["to_next_sentence"] <= 0.6) or \
        (d["since_sentence"] is not None and d["since_sentence"] <= 0.25)  # noqa: E731
    signed = [d["nearest_onset"] for d in d_cut if d["nearest_onset"] is not None and abs(d["nearest_onset"]) <= 0.4]
    hist = {}
    for s in signed:                      # positive = the word starts after the cut (cut leads the word)
        b = round(round(s / 0.08) * 0.08, 2)
        hist[b] = hist.get(b, 0) + 1
    # shots per sentence and cuts in the middle of a sentence
    per_sentence = []
    for a, b in zip(sent_onsets, sent_onsets[1:] + [ends[-1] if ends else 0]):
        per_sentence.append(sum(1 for c in speech if a - 0.25 <= c < b - 0.25))
    gaps = [onsets[i + 1] - ends[i] for i in range(len(words) - 1)]
    return {
        "cuts_in_speech": len(speech),
        "cut_within_0.12s_of_word_onset": share(d_cut, near),
        "random_within_0.12s_of_word_onset": share(d_base, near),
        "cut_within_0.04s_of_word_onset": share(d_cut, tight),
        "random_within_0.04s_of_word_onset": share(d_base, tight),
        "cut_in_pause_0.15s_plus": share(d_cut, gap),
        "random_in_pause_0.15s_plus": share(d_base, gap),
        "cut_at_sentence_start": share(d_cut, at_sent),
        "random_at_sentence_start": share(d_base, at_sent),
        "cut_minus_word_onset_histogram_s": dict(sorted(hist.items())),
        "median_cut_lead_before_next_word_s": pct([d["to_next_onset"] for d in d_cut
                                                   if d["to_next_onset"] is not None and d["to_next_onset"] < 1], 0.5),
        "cuts_per_sentence_median": statistics.median(per_sentence) if per_sentence else None,
        "cuts_per_sentence_p90": pct(per_sentence, 0.9),
        "sentences": len(sent_onsets),
        "words": len(words),
        "wpm": round(len(words) / ((ends[-1] - onsets[0]) / 60), 1) if words else None,
        "pause_share_over_0.3s": round(sum(1 for g in gaps if g > 0.3) / max(1, len(gaps)), 3),
        "median_sentence_pause_s": pct([onsets[i] - ends[i - 1] for i in sent_start[1:]], 0.5),
    }


STOP = set("the and for with that this from was were are but not you your his her its they them have has had "
           "into over than then what when who how all can out one our".split())
OCR_PS = Path(__file__).resolve().parent / "ocr_windows.ps1"
FPS = 5


def ocr_frames(media, tmp):
    """Words on screen in every frame at FPS, read by the OCR built into Windows."""
    fdir = tmp / "frames"
    fdir.mkdir()
    _ffmpeg(["-i", str(media), "-vf", f"fps={FPS},scale=960:-2", "-q:v", "4", str(fdir / "f%06d.jpg")], timeout=1800)
    out = tmp / "ocr.jsonl"
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OCR_PS), str(fdir), str(out)],
                   check=True, timeout=7200)
    frames = []
    for line in out.read_text(encoding="utf-8-sig").splitlines():
        r = json.loads(line)
        k = int(re.search(r"(\d+)", r["file"]).group(1)) - 1
        ws = r.get("words") or []
        ws = [ws] if isinstance(ws, dict) else ws
        frames.append((k / FPS, [w["t"] for w in ws]))
    frames.sort()
    return frames


def text_events(frames, words, cuts):
    """When a word appears on screen, compared with when the narrator says it."""
    spoken = {}
    for w in words:
        for t in align.norm(w["w"]):
            spoken.setdefault(t, []).append(w["start"])
    toks = []
    for t, ws in frames:
        toks.append((t, len(ws), {x for w in ws for x in align.norm(w) if len(x) >= 3 and x not in STOP}))
    events, seen_until = [], {}
    for i, (t, n, cur) in enumerate(toks):
        nxt = toks[i + 1][2] if i + 1 < len(toks) else set()
        for tok in cur:
            last = seen_until.get(tok)
            if (last is None or t - last > 1.0) and tok in nxt:       # new, and still there next frame
                j = i
                while j + 1 < len(toks) and tok in toks[j + 1][2] | (toks[j + 2][2] if j + 2 < len(toks) else set()):
                    j += 1
                said = spoken.get(tok, [])
                near = min(said, key=lambda s: abs(s - t)) if said else None
                events.append({"t": t, "tok": tok, "frame_words": n, "dwell": toks[j][0] - t + 1 / FPS,
                               "delta": round(t - near, 2) if near is not None and abs(t - near) <= 5 else None,
                               "on_cut": any(abs(c - t) <= 0.25 for c in cuts)})
            seen_until[tok] = t
    return events


def summarize_text(events):
    def block(evs):
        matched = [e for e in evs if e["delta"] is not None]
        d = [e["delta"] for e in matched]
        return {
            "appearances": len(evs),
            "spoken_within_5s": round(len(matched) / len(evs), 3) if evs else None,
            "delta_median_s": pct(d, 0.5), "delta_p25_s": pct(d, 0.25), "delta_p75_s": pct(d, 0.75),
            "within_0.25s": round(sum(abs(x) <= 0.25 for x in d) / len(d), 3) if d else None,
            "early_over_0.25s": round(sum(x < -0.25 for x in d) / len(d), 3) if d else None,
            "late_over_0.25s": round(sum(x > 0.25 for x in d) / len(d), 3) if d else None,
            "on_a_cut": round(sum(e["on_cut"] for e in matched) / len(matched), 3) if matched else None,
            "dwell_median_s": pct([e["dwell"] for e in matched], 0.5),
        }
    return {"title_like (<=12 words on screen)": block([e for e in events if e["frame_words"] <= 12]),
            "dense (documents, UI; >12 words)": block([e for e in events if e["frame_words"] > 12])}


def strips(media, cuts, words, folder, vid, n=10):
    """Frames around n moments (cuts or text appearances), with the words being spoken printed underneath."""
    from PIL import Image, ImageDraw, ImageFont
    folder.mkdir(parents=True, exist_ok=True)
    offs = [-0.3, 0.1, 0.4, 0.8, 1.3, 2.0]
    pick = [cuts[int(i * len(cuts) / n)] for i in range(n)] if len(cuts) >= n else cuts
    try:
        f = ImageFont.truetype("arial.ttf", 15)
    except OSError:
        f = ImageFont.load_default()
    made = []
    for k, c in enumerate(pick):
        tiles = []
        for o in offs:
            p = folder / f"_{k}_{o}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0, c + o):.3f}", "-i", str(media),
                            "-frames:v", "1", "-vf", "scale=320:-2", str(p)], check=True)
            tiles.append(Image.open(p).convert("RGB"))
            p.unlink()
        tw, th = tiles[0].size
        sheet = Image.new("RGB", (tw * len(tiles), th + 70), (16, 16, 16))
        d = ImageDraw.Draw(sheet)
        for i, (o, t) in enumerate(zip(offs, tiles)):
            sheet.paste(t, (i * tw, 0))
            d.text((i * tw + 4, 4), f"cut{o:+.1f}s", fill=(255, 255, 0), font=f)
        span = [w for w in words if c - 1.0 <= w["start"] <= c + 2.4]
        x0 = lambda t: int((t - (c - 0.3)) / (offs[-1] + 0.3 + 0.32) * sheet.width)  # noqa: E731
        d.line([(x0(c), th), (x0(c), th + 70)], fill=(255, 80, 80))
        for j, w in enumerate(span):
            x = x0(w["start"])
            if 0 <= x < sheet.width:
                d.text((x, th + 6 + (j % 3) * 20), w["w"], fill=(230, 230, 230), font=f)
        out = folder / f"{vid}-{k:02d}-{c:07.2f}.jpg"
        sheet.save(out, quality=80)
        made.append(out.name)
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--rights-basis", required=True)
    ap.add_argument("--strips", type=Path, required=True, help="folder for review strips (delete after review)")
    ap.add_argument("--per-video", type=int, default=10)
    ap.add_argument("--pause", type=float, default=20)
    args = ap.parse_args()
    results = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for n, v in enumerate(args.videos):
        if n:
            time.sleep(args.pause)
        url = canonical_video(v)
        vid = url.rsplit("=", 1)[1]
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="fern-sync-") as d:
                tmp = Path(d)
                url, media = media_for(url)  # kept in library/ for re-analysis
                info = probe(media)
                cuts = cuts_of(media)
                words = words_of(media, tmp)
                rel = relate(cuts, words, info["duration_seconds"])
                events = text_events(ocr_frames(media, tmp), words, cuts)
                rel["on_screen_text"] = summarize_text(events)
                # review strips around title-like words that the narrator also says
                picks = [e for e in events if e["frame_words"] <= 12 and e["delta"] is not None]
                picks = [picks[int(i * len(picks) / args.per_video)] for i in range(args.per_video)] \
                    if len(picks) > args.per_video else picks
                made = strips(media, [e["t"] for e in picks], words, args.strips, vid, len(picks))
            deleted = False  # kept on purpose: see library.py
        except BlockedError as exc:
            print(f"stopped: {exc}")
            break
        results[vid] = {"url": url, "analyzed_at": datetime.now(timezone.utc).isoformat(),
                        "rights_basis": args.rights_basis, "duration_s": info["duration_seconds"],
                        "cuts": len(cuts), **rel, "strips": len(made), "media_deleted": deleted, "media_kept": str(media),
                        "seconds": round(time.monotonic() - started, 1)}
        OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
        tx = rel["on_screen_text"]["title_like (<=12 words on screen)"]
        print(f"{vid}: {len(cuts)} cuts, {rel['words']} words; cut on onset +-0.04 s "
              f"{rel['cut_within_0.04s_of_word_onset']} (random {rel['random_within_0.04s_of_word_onset']}); "
              f"text appearances {tx['appearances']}, median text-minus-voice {tx['delta_median_s']} s; "
              f"media deleted {deleted}", flush=True)


if __name__ == "__main__":
    main()
