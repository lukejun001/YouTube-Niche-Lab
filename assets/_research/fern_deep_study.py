"""Deeper look at how a reference channel builds its shots: motion, shot type, text density, sound layers.

    # 1. measure (downloads with the lab analyzer's downloader, measures, deletes the media)
    python assets/_research/fern_deep_study.py measure VIDEO_ID [...] --rights-basis "..." --work DIR
    python assets/_research/fern_deep_study.py measure --local path/to/video.mp4 --work DIR   # validation
    # 2. a person or chat looks at DIR/sheet-<id>.jpg and writes DIR/labels-<id>.json  {"0": "3d", ...}
    # 3. merge: shot-type mix from the labels, aggregate numbers into fern-deep.json, deletes the sheets
    python assets/_research/fern_deep_study.py merge --work DIR

Per shot (shots = FFmpeg scene cuts, as the analyzer finds them):
- motion: 4x4 block phase correlation on 320x180 frames at 5 fps; a fitted translation + zoom model is the
  camera move, the block residual and the compensated pixel difference are object motion
- text: words read by the OCR built into Windows (ocr_windows.ps1) at 2 fps
- image features: saturation, edge density, share of near-white and near-black pixels
Sound (16 kHz mono): speech intervals from the local speech model (assets/_kit/align.py); level of what
plays in the pauses (music bed, effects) against the voice, full band and 200-5000 Hz; low-band hits
(booms, drums) per minute and how often one lands from 0.25 s before to 0.15 s after a cut, against random
times. Swishes and ticks are not measured: they could not be told apart from speech on a synthetic test.
Only aggregate numbers are written. The media is kept in library/ (library.py); frames live in a temporary folder;
the review sheets in --work are deleted by `merge`.
"""
import argparse
import json
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "assets" / "_kit"))
import align  # noqa: E402
from niche_lab.analyze import SCENE_THRESHOLD, _ffmpeg, parse_cuts, probe  # noqa: E402,F401

HERE = Path(__file__).resolve().parent
OUT = HERE / "fern-deep.json"
OCR_PS = HERE / "ocr_windows.ps1"
FPS = 5           # motion and image features
OCR_FPS = 2
W, H = 320, 180
SR = 16000
TYPES = ("3d", "2d", "photo", "footage", "map", "text", "ui", "document", "interview", "other")


# ------------------------------------------------------------------------------ pictures
sys.path.insert(0, str(Path(__file__).resolve().parent))

def _peak(a, b):
    """Sub-pixel shift between two equal blocks by phase correlation; (dx, dy, confidence)."""
    fa, fb = np.fft.fft2(a), np.fft.fft2(b)
    r = fa * np.conj(fb)
    r /= np.abs(r) + 1e-9
    c = np.fft.ifft2(r).real
    iy, ix = np.unravel_index(np.argmax(c), c.shape)
    conf = float(c[iy, ix])

    def sub(i, n, line):
        l, m, rr = line[(i - 1) % n], line[i], line[(i + 1) % n]
        d = l - 2 * m + rr
        off = 0.5 * (l - rr) / d if abs(d) > 1e-9 else 0.0
        v = i + off
        return v - n if v > n / 2 else v
    dy = sub(iy, c.shape[0], c[:, ix])
    dx = sub(ix, c.shape[1], c[iy, :])
    return dx, dy, conf


_WIN = None


def motion(prev, cur):
    """Camera move (translation + zoom, % of width per frame) and object motion between two gray frames."""
    global _WIN
    gy, gx = 4, 4
    bh, bw = H // gy, W // gx
    if _WIN is None:
        _WIN = np.outer(np.hanning(bh), np.hanning(bw))
    vecs, pos = [], []
    for j in range(gy):
        for i in range(gx):
            a = prev[j * bh:(j + 1) * bh, i * bw:(i + 1) * bw]
            b = cur[j * bh:(j + 1) * bh, i * bw:(i + 1) * bw]
            if a.std() < 2 and b.std() < 2:           # flat block: no information
                continue
            dx, dy, conf = _peak((b - b.mean()) * _WIN, (a - a.mean()) * _WIN)
            if conf < 0.05:
                continue
            vecs.append((dx, dy))
            pos.append(((i + 0.5) * bw - W / 2, (j + 0.5) * bh - H / 2))
    diff = float(np.mean(np.abs(cur - prev))) / 255
    if len(vecs) < 4:
        return {"cam": 0.0, "zoom": 0.0, "resid": 0.0, "diff": diff, "comp": diff}
    v, p = np.array(vecs), np.array(pos)
    # model: v = t + s * p  (translation t, zoom s); least squares over blocks
    A = np.zeros((2 * len(v), 3))
    A[0::2, 0] = 1
    A[1::2, 1] = 1
    A[0::2, 2] = p[:, 0]
    A[1::2, 2] = p[:, 1]
    sol, *_ = np.linalg.lstsq(A, v.reshape(-1), rcond=None)
    tx, ty, s = sol
    resid = float(np.median(np.hypot(*(v - (np.array([tx, ty]) + s * p)).T)))
    # compensated difference: shift by the integer translation, compare the middle
    sx, sy = int(round(tx)), int(round(ty))
    m = 12
    moved = np.roll(np.roll(prev, sy, axis=0), sx, axis=1)
    comp = float(np.mean(np.abs(cur[m:-m, m:-m] - moved[m:-m, m:-m]))) / 255
    cam = float(np.hypot(tx, ty) + abs(s) * W / 2)
    return {"cam": cam / W * 100, "zoom": float(s) * 100, "resid": resid / W * 100, "diff": diff, "comp": comp}


def frame_features(rgb):
    f = rgb.astype(np.float32)
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / (mx + 1e-6), 0)
    gray = f.mean(axis=2)
    gxx = np.abs(np.diff(gray, axis=1))[:-1, :]
    gyy = np.abs(np.diff(gray, axis=0))[:, :-1]
    edges = float(np.mean((gxx + gyy) > 40))
    return {"sat": float(sat.mean()), "edges": edges, "white": float(np.mean(gray > 215)),
            "black": float(np.mean(gray < 20)), "bright": float(gray.mean() / 255)}, gray


def read_frames(media):
    """Yield (t, rgb) at FPS, 320x180, streamed from FFmpeg."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(media), "-vf", f"fps={FPS},scale={W}:{H}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    n, size = 0, W * H * 3
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        yield n / FPS, np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        n += 1
    p.wait()


def ocr_counts(media, tmp):
    fdir = tmp / "ocr"
    fdir.mkdir()
    _ffmpeg(["-i", str(media), "-vf", f"fps={OCR_FPS},scale=960:-2", "-q:v", "4", str(fdir / "f%06d.jpg")],
            timeout=1800)
    out = tmp / "ocr.jsonl"
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OCR_PS), str(fdir),
                    str(out)], check=True, timeout=7200)
    counts = []
    for line in out.read_text(encoding="utf-8-sig").splitlines():
        r = json.loads(line)
        k = int(re.search(r"(\d+)", r["file"]).group(1)) - 1
        ws = r.get("words") or []
        ws = [ws] if isinstance(ws, dict) else ws
        good = [w["t"] for w in ws if re.fullmatch(r"[A-Za-z][A-Za-z'\-]+|\d[\d,.:%]*", w["t"].strip(".,;:!?\"()"))]
        counts.append((k / OCR_FPS, len(good)))
    shutil.rmtree(fdir)
    return sorted(counts)


# ------------------------------------------------------------------------------ sound
def read_audio(media, tmp):
    wav = tmp / "a.wav"
    _ffmpeg(["-y", "-i", str(media), "-vn", "-ac", "1", "-ar", str(SR), str(wav)])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-f", "f32le", "-"], capture_output=True,
                         check=True).stdout
    return wav, np.frombuffer(raw, np.float32)


def sound(x, words, cuts, duration, debug=False):
    n, hop = 512, 160                               # 32 ms window, 10 ms hop
    frames = (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(frames)[:, None]
    spec = (np.abs(np.fft.rfft(x[idx] * np.hanning(n), axis=1)) + 1e-9).astype(np.float32)
    t = np.arange(frames) * hop / SR
    rms_db = 20 * np.log10(np.sqrt(np.mean(x[idx] ** 2, axis=1)) + 1e-9)
    flat = np.exp(np.mean(np.log(spec), axis=1)) / np.mean(spec, axis=1)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    low = spec[:, freqs < 200].sum(axis=1) / spec.sum(axis=1)
    band = (freqs >= 200) & (freqs <= 5000)          # where the voice lives; bass drones don't dominate
    band_db = 10 * np.log10(np.mean(spec[:, band] ** 2, axis=1) + 1e-12)
    logspec = np.log(spec)

    # speech mask from the timed words
    speech = np.zeros(frames, bool)
    ivs = []
    for w in words:
        a, b = w["start"] - 0.05, w["end"] + 0.05
        if ivs and a - ivs[-1][1] < 0.25:
            ivs[-1][1] = max(ivs[-1][1], b)
        else:
            ivs.append([a, b])
    for a, b in ivs:
        speech[(t >= a) & (t < b)] = True
    span = (t >= (words[0]["start"] if words else 0)) & (t <= (words[-1]["end"] if words else duration))
    gaps = span & ~speech
    # keep only pauses of 0.3 s or more, skipping their first and last 50 ms
    g = gaps.copy()
    k = 0
    while k < frames:
        if gaps[k]:
            j = k
            while j < frames and gaps[j]:
                j += 1
            if (j - k) * hop / SR < 0.3:
                g[k:j] = False
            else:
                g[k:k + 5] = False
                g[max(k, j - 5):j] = False
            k = j
        else:
            k += 1
    sp_db = float(np.median(rms_db[speech])) if speech.any() else None
    gap_db = float(np.median(rms_db[g])) if g.any() else None
    sp_band = float(np.median(band_db[speech])) if speech.any() else None
    gap_band = float(np.median(band_db[g])) if g.any() else None
    bed_present = float(np.mean(rms_db[g] > -50)) if g.any() else None
    # onsets: local maxima of flux above a running median + 3 MAD
    # low-band hits (< 150 Hz: booms, drums, bass hits). A high band (> 5 kHz) was tried for swishes and ticks
    # but could not be told apart from the narrator's "s" and "t" sounds on a synthetic mix, so it is not used.
    def band_peaks(mask, k=10):
        fl = np.concatenate([[0], np.maximum(0, np.diff(logspec[:, mask], axis=0)).mean(axis=1)])
        med = np.median(fl)
        mad = np.median(np.abs(fl - med)) + 1e-9
        return np.array([t[i] for i in range(5, frames - 5) if fl[i] == fl[i - 5:i + 6].max() and fl[i] > med + k * mad])
    low_t = band_peaks(freqs < 150)
    minutes = duration / 60
    rng = random.Random(3)
    base = [rng.uniform(0, duration) for _ in range(3000)]

    def hit_share(times, pts, lo=-0.25, hi=0.15):
        """Share of `times` with a band hit from lo s before to hi s after (effects lead their cut a little)."""
        if not len(times) or not len(pts):
            return None
        pts = np.asarray(pts)
        return round(float(np.mean([np.any((pts - x >= lo) & (pts - x <= hi)) for x in times])), 3)
    in_pause = lambda pts: [x for x in pts if g[min(frames - 1, int(x * SR / hop))]]  # noqa: E731
    if debug:
        return {"low": low_t.tolist()}
    cut_low, rnd_low = hit_share(cuts, low_t), hit_share(base, low_t)
    return {
        "speech_level_db": round(sp_db, 1) if sp_db is not None else None,
        "pause_level_db": round(gap_db, 1) if gap_db is not None else None,
        "bed_minus_voice_db": round(gap_db - sp_db, 1) if None not in (gap_db, sp_db) else None,
        "bed_minus_voice_db_200_5000hz": round(gap_band - sp_band, 1) if None not in (gap_band, sp_band) else None,
        "pauses_with_sound_over_-50db": round(bed_present, 3) if bed_present is not None else None,
        "pause_flatness_median": round(float(np.median(flat[g])), 3) if g.any() else None,
        "pause_low_freq_share_median": round(float(np.median(low[g])), 3) if g.any() else None,
        "low_hits_per_min": round(len(low_t) / minutes, 1),
        "low_hits_in_pauses_per_min": round(len(in_pause(low_t)) / minutes, 1),
        "cuts_with_low_hit": cut_low, "random_with_low_hit": rnd_low,
        "low_hit_on_cut_excess": round((cut_low or 0) - (rnd_low or 0), 3) if cuts else None,
    }


def find_cuts(media):
    """Cuts at native frame rate: peaks of FFmpeg's per-frame scene score that stand out from their
    neighbourhood (a fixed 0.3 threshold misses cuts between two dark shots)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(media), "-vf",
                        "scale=160:-2,select='gte(scene,0)',metadata=print:file=-", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    ts, sc = [], []
    for line in r.stdout.splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            ts.append(float(m.group(1)))
        m = re.search(r"scene_score=([0-9.]+)", line)
        if m:
            sc.append(float(m.group(1)))
    n = min(len(ts), len(sc))
    ts, sc = np.array(ts[:n]), np.array(sc[:n])
    cuts, last = [], -1.0
    for i in range(1, n - 1):
        lo, hi = max(0, i - 15), min(n, i + 16)
        nb = np.concatenate([sc[lo:i], sc[i + 1:hi]])
        base = np.median(nb) if len(nb) else 0
        if sc[i] >= sc[i - 1] and sc[i] >= sc[i + 1] and (sc[i] > 0.3 or (sc[i] > 0.08 and sc[i] > 6 * base + 0.03)) \
                and ts[i] - last > 0.25:
            cuts.append(round(float(ts[i]), 3))
            last = ts[i]
    return cuts


# ------------------------------------------------------------------------------ one video
def auto_type(s):
    """Cheap guess from features; the review sheet is the real classification."""
    if s["words"] >= 20 and s["white"] > 0.25:
        return "ui/document"
    if s["words"] >= 20:
        return "document"
    if 1 <= s["words"] <= 12 and s["edges"] < 0.04 and s["black"] > 0.4:
        return "text"
    if s["local"] > 0.25:
        return "moving (footage/3d/animation)"
    if s["camera"] > 0.4:
        return "still with camera move"
    return "static"


def measure_media(media, tmp, sheet_dir, vid, sample=40):
    info = probe(media)
    dur = info["duration_seconds"]
    cuts = find_cuts(media)
    cuts_fixed = parse_cuts(_ffmpeg(["-i", str(media), "-vf",
                                     f"scale=160:-2,select='gt(scene,{SCENE_THRESHOLD})',showinfo",
                                     "-an", "-f", "null", "-"]))
    bounds = [0.0] + cuts + [dur]
    per = []                                          # per frame
    prev = None
    for t, rgb in read_frames(media):
        feats, gray = frame_features(rgb)
        m = motion(prev, gray) if prev is not None else None
        per.append((t, feats, m))
        prev = gray
    ocr = ocr_counts(media, tmp)
    shots = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a < 0.2:
            continue
        fr = [p for p in per if a + 0.2 <= p[0] < b - 0.1] or [min(per, key=lambda p: abs(p[0] - (a + b) / 2))]
        ms = [p[2] for p in fr if p[2] is not None]
        oc = [c for tt, c in ocr if a <= tt < b] or [min(ocr, key=lambda o: abs(o[0] - (a + b) / 2))[1]] if ocr else [0]
        s = {"start": round(a, 2), "dur": round(b - a, 2),
             "camera": round(statistics.median([x["cam"] for x in ms]) * FPS, 3) if ms else 0.0,   # % width / s
             "zoom": round(statistics.median([abs(x["zoom"]) for x in ms]) * FPS, 3) if ms else 0.0,
             "local": round(statistics.median([x["resid"] for x in ms]) * FPS, 3) if ms else 0.0,
             "comp": round(statistics.median([x["comp"] for x in ms]), 4) if ms else 0.0,
             "words": int(statistics.median(oc)),
             **{k: round(statistics.mean([p[1][k] for p in fr]), 3) for k in ("sat", "edges", "white", "black", "bright")}}
        s["auto"] = auto_type(s)
        shots.append(s)
    # review sheet: middle frame of `sample` evenly spread shots
    from PIL import Image, ImageDraw, ImageFont
    pick = sorted(set(int(i * len(shots) / sample) for i in range(min(sample, len(shots)))))
    tw, th, cols = 300, 169, 8
    rows = (len(pick) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 18)), (10, 10, 10))
    d = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype("arial.ttf", 13)
    except OSError:
        f = ImageFont.load_default()
    for n, i in enumerate(pick):
        s = shots[i]
        p = tmp / f"s{i}.jpg"
        tt = s["start"] + s["dur"] / 2
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tt:.2f}", "-i", str(media), "-frames:v", "1",
                        "-vf", f"scale={tw}:{th}", str(p)], check=True)
        x, y = (n % cols) * tw, (n // cols) * (th + 18)
        sheet.paste(Image.open(p).convert("RGB"), (x, y))
        p.unlink()
        d.text((x + 3, y + th + 2), f"#{i}  {s['dur']:.1f}s  cam {s['camera']:.1f} loc {s['local']:.1f}  w{s['words']}",
               fill=(255, 230, 0), font=f)
    sheet_dir.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_dir / f"sheet-{vid}.jpg", quality=82)
    wav, x = read_audio(media, tmp)
    words = align.words(wav, cache=False)
    snd = sound(x, words, cuts, dur)
    return {"duration_s": dur, "cuts": len(cuts), "cuts_fixed_threshold": len(cuts_fixed), "shots": shots,
            "sampled": pick, "sound": snd}


def summarize(m, labels=None):
    shots, dur = m["shots"], m["duration_s"]

    def share(f):
        return round(sum(s["dur"] for s in shots if f(s)) / dur, 3)
    out = {
        "shots": len(shots),
        "static_runtime_share": share(lambda s: s["camera"] < 0.4 and s["local"] < 0.25 and s["comp"] < 0.01),
        "camera_move_runtime_share": share(lambda s: s["camera"] >= 0.4),
        "object_motion_runtime_share": share(lambda s: s["local"] >= 0.25 or s["comp"] >= 0.03),
        "camera_speed_median_pct_width_per_s": round(statistics.median([s["camera"] for s in shots]), 2),
        "object_motion_median": round(statistics.median([s["local"] for s in shots]), 3),
        "text_any_shot_share": round(sum(s["words"] >= 1 for s in shots) / len(shots), 3),
        "text_shot_share_3plus_words": round(sum(s["words"] >= 3 for s in shots) / len(shots), 3),
        "words_on_screen_median_when_any": statistics.median([s["words"] for s in shots if s["words"] >= 1] or [0]),
        "auto_type_runtime_share": {k: share(lambda s, k=k: s["auto"] == k) for k in sorted({s["auto"] for s in shots})},
        "sound": m["sound"],
    }
    if labels:
        lab = {int(k): v for k, v in labels.items() if v in TYPES}
        tot = sum(shots[i]["dur"] for i in lab) or 1
        out["reviewed_type_runtime_share"] = {k: round(sum(shots[i]["dur"] for i, v in lab.items() if v == k) / tot, 3)
                                              for k in TYPES if any(v == k for v in lab.values())}
        out["reviewed_shots"] = len(lab)
        # how well the cheap guess agreed with the review, by coarse group
        def coarse(v):
            return {"3d": "moving", "2d": "moving", "footage": "moving", "interview": "moving", "photo": "still", "map": "still",
                    "text": "text", "ui": "doc", "document": "doc"}.get(v, "other")

        def coarse_auto(a):
            return {"moving (footage/3d/animation)": "moving", "still with camera move": "still", "static": "still",
                    "text": "text", "ui/document": "doc", "document": "doc"}.get(a, "other")
        agree = [coarse(v) == coarse_auto(shots[i]["auto"]) for i, v in lab.items()]
        out["auto_vs_review_agreement"] = round(sum(agree) / len(agree), 3) if agree else None
    return out


def cmd_measure(a):
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    items = [("local:" + Path(a.local).stem, Path(a.local))] if a.local else [(v, None) for v in a.videos]
    for n, (vid, local) in enumerate(items):
        if n:
            time.sleep(a.pause)
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="fern-deep-") as d:
            tmp = Path(d)
            if local:
                media, url = local, str(local)
            else:
                from niche_lab.video_sample import BlockedError
                from library import media_for
                try:
                    url, media = media_for(vid)  # kept in library/ for re-analysis
                    vid = url.rsplit("=", 1)[1]
                except BlockedError as exc:
                    print(f"stopped: {exc}", flush=True)
                    return
            m = measure_media(media, tmp, work, vid.replace(":", "-"))
        m.update({"video": vid, "url": url, "rights_basis": a.rights_basis or "own video (validation)",
                  "analyzed_at": datetime.now(timezone.utc).isoformat(),
                  "media_deleted": False, "media_kept": str(media),
                  "seconds": round(time.monotonic() - started, 1)})
        (work / f"shots-{vid.replace(':', '-')}.json").write_text(json.dumps(m), encoding="utf-8")
        s = summarize(m)
        print(f"{vid}: {s['shots']} shots; static {s['static_runtime_share']}, camera {s['camera_move_runtime_share']}, "
              f"objects {s['object_motion_runtime_share']}; text in {s['text_any_shot_share']} of shots; "
              f"bass hit on cut {m['sound']['cuts_with_low_hit']} (random {m['sound']['random_with_low_hit']}); "
              f"media deleted {m['media_deleted']}", flush=True)


def cmd_merge(a):
    work = Path(a.work)
    results = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for f in sorted(work.glob("shots-*.json")):
        vid = f.stem[len("shots-"):]
        m = json.loads(f.read_text(encoding="utf-8"))
        lab = work / f"labels-{vid}.json"
        labels = json.loads(lab.read_text(encoding="utf-8")) if lab.exists() else None
        results[vid] = {"url": m["url"], "rights_basis": m["rights_basis"], "analyzed_at": m["analyzed_at"],
                        "duration_s": m["duration_s"], "cuts": m["cuts"], "media_deleted": m["media_deleted"],
                        **summarize(m, labels)}
        sheet = work / f"sheet-{vid}.jpg"
        if sheet.exists() and labels is not None:
            sheet.unlink()
    OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {OUT}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure")
    m.add_argument("videos", nargs="*")
    m.add_argument("--local")
    m.add_argument("--rights-basis")
    m.add_argument("--work", required=True)
    m.add_argument("--pause", type=float, default=20)
    g = sub.add_parser("merge")
    g.add_argument("--work", required=True)
    a = ap.parse_args()
    if a.cmd == "measure":
        if not a.local and not (a.videos and a.rights_basis):
            sys.exit("give VIDEO_IDs with --rights-basis, or --local FILE")
        cmd_measure(a)
    else:
        cmd_merge(a)


if __name__ == "__main__":
    main()
