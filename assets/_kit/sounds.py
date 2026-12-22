"""A searchable database of real recorded sound effects, so the kit stops synthesizing whooshes and paper.

Source: the free Sonniss GDC Game Audio Bundles (2015-2026, about 250 GB in all). Licence (v2.0, read 2026-12-21,
https://sonniss.com/gdc-bundle-license/): personal and commercial use in unlimited projects, monetized videos
included, no attribution required; not allowed: selling or redistributing the sounds as sound effects, claiming
authorship, or AI/ML training (so this tool never trains on them). Downloads follow the licence version published on
the download date, which `fetch` records per file.

Nothing is downloaded whole. `catalog` reads only the file list at the end of each official zip (HTTP range requests,
a few MB per zip) into `sounds/sounds.db`; `pull` and `fetch` then download single files out of the zips, check their
CRC, convert them to 44.1 kHz and measure them. So the database knows every file in every bundle, and the disk only
holds what the kit uses.

    python assets/_kit/sounds.py catalog                   # list every file in every bundle (once, ~10 min)
    python assets/_kit/sounds.py stats                     # how many files match each kind
    python assets/_kit/sounds.py search whoosh cinematic   # search names; --kind, --have, --limit
    python assets/_kit/sounds.py pull --per-kind 24        # fetch the best-named candidates for every kind
    python assets/_kit/sounds.py fetch 1234 5678           # fetch files by id
    python assets/_kit/sounds.py sheet whoosh              # spectrogram contact sheet of what we have, to review
    python assets/_kit/sounds.py reject 1234 --why "car pass, not a whoosh"

The kit's `audio.sfx(kind, n)` and `audio.ambience(kind, ...)` use `pick()` / `bed()` from here when files of that kind
have been fetched, and fall back to their synthesized versions otherwise.
"""
import argparse
import json
import re
import sqlite3
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

KIT = Path(__file__).resolve().parent
ROOT = KIT / "sounds"
DB = ROOT / "sounds.db"
FILES = ROOT / "files"    # old layout (kept files); no longer used
CACHE = ROOT / "cache"    # sounds streamed for one render; clear_cache() empties it
SR = 44100
UA = "video-kit-media-sourcing/0.1 (local research tool)"
LICENCE = "Sonniss GDC Game Audio Bundle licence v2.0 (https://sonniss.com/gdc-bundle-license/), read 2026-12-21"

_D = "https://downloads.sonniss.com/"
BUNDLES = {
    "2015": [_D + f"Sonniss.com%20-%20GDC%20-%20Game%20Audio%20Bundle%20{i}of5.zip" for i in range(1, 6)],
    "2016": [_D + f"Sonniss.com%20-%20GDC%202016-%20Game%20Audio%20Bundle%20Part%20{i}of6.zip" for i in range(1, 7)],
    "2017": [_D + f"Sonniss.com%20-%20GDC%202017%20-%20Game%20Audio%20Bundle%20Part%20{i}of9.zip" for i in range(1, 10)],
    "2018": [_D + f"Sonniss.com%20-%20GDC%202018%20-%20Game%20Audio%20Bundle%20Part%20{i}of8.zip" for i in range(1, 9)],
    "2019": [_D + f"Sonniss.com%20-%20GDC%202019%20-%20Game%20Audio%20Bundle%20Part%20{i}of8.zip" for i in range(1, 9)],
    "2020": [_D + f"Sonniss.com%20-%20GDC%202020%20-%20Game%20Audio%20Bundle%20Part{i}of14.zip" for i in range(1, 15)],
    "2023": [_D + f"Sonniss.com-GDC2023-GameAudioBundle{i}of14.zip" for i in range(1, 15)],
    "2024": [_D + f"Sonniss.com-GDC2024-GameAudioBundle{i}of9.zip" for i in range(1, 10)],
    "2026": [_D + f"Sonniss.com-GDC2026-GameAudioBundle{i}of5.zip" for i in range(1, 6)],
}

# kind -> (name must match, name must not match, seconds min, seconds max, max MB to fetch)
W = r"(?<![a-z])"   # word start (paths use _ - space and camelCase, so \b is too strict)
KINDS = {
    "whoosh":  (W + r"(whoosh|woosh|swoosh|swish|swipe|whip|transition|swoop|whsh|swsh)", r"car|vehicle|engine|plane|jet|bike|train|"
                r"sword|blade|arrow|bullet|gun|magic|spell|cartoon|ui_|button|vocal|voice", 0.25, 3.0, 25),
    "impact":  (W + r"(impact|impt|hit|boom|braam|thud|slam|sub.?drop|trailer.?hit|cinematic.?hit|downer|stinger|stngr)",
                r"punch|body|face|kick|footstep|gun|bullet|sword|melee|glass|bat_|ball|cartoon|comic|vocal|"
                r"door|car|metal_?hit_?small|ui_", 0.5, 8.0, 40),
    "riser":   (W + r"(riser|rise|risr|uplifter|build.?up|swell|tension.?rise|reverse.?(cymbal|swell|hit))",
                r"vocal|voice|sunrise|enterprise|surprise", 1.5, 12.0, 40),
    "paper":   (W + r"(paper|papr|page|book|newspaper|letter|envelope|document|map.?(fold|unfold|handl)|parchment|card(board)?)",
                r"tear.?big|rip.?huge|shred.?machine|fire|burn", 0.15, 4.0, 15),
    "pin":     (W + r"(thumb.?tack|push.?pin|drawing.?pin|pin.?(insert|stick|board)|cork.?board)",
                r"bowling|grenade|pinball|spin|hairpin|cork.?pop|tackle", 0.05, 2.0, 10),
    "ping":    (W + r"(ping|blip|pop|bubble|notification|marker|location|bleep)", r"popcorn|gun|cork|balloon.?pop.?big|"
                r"sonar.?long|cartoon|sci.?fi|bubbles", 0.05, 1.8, 10),
    "type":    (W + r"(typewriter|typing|keyboard|keystroke|key.?press|offc.?type)", r"piano|synth|midi", 0.1, 3.0, 15),
    "shutter": (W + r"(shutter|camera|polaroid|photo.?snap|flash.?bulb)", r"drone|security|video|cctv|move", 0.1, 2.5, 10),
    "stamp":   (W + r"(stamp|stapl|rubber.?stamp|ink.?stamp|seal.?press)", r"stampede|foot|horse|arena|crowd|cheer", 0.1, 2.0, 10),
    "tick":    (W + r"(clock|tick|tock|metronome|watch.?tick)", r"bomb|alarm.?ring", 0.03, 1.5, 10),
    # beds (looped under a scene)
    "wind":    (W + r"(wind|gust|blizzard|breeze|storm.?wind)", r"chime|instrument|window|winding|rewind|winder|"
                r"wind.?up|car|interior.?car", 8, 600, 60),
    "sea":     (W + r"(ocean|sea|waves?|surf|shore|watr.?(wave|surf|lap)|harbou?r|beach|coast|port.?amb|dock|lapping)", r"seat|search|"
                r"season|wave.?form|wavetable|sine|heat.?wave|shock.?wave|underwater.?bubbl", 8, 600, 60),
    "room":    (W + r"(room.?tone|roomtone|amb.?room|interior|office.?amb|library.?amb|hall.?amb|quiet.?room|house.?amb)",
                r"car|vehicle|crowd.?loud|club|party", 8, 600, 60),
    "ship":    (W + r"(ship|boat|sail|vhcl.?boat|rigging|hull|mast|creak.?wood|wooden.?creak|rope.?creak|deck)", r"spaceship|"
                r"star.?ship|relationship|engine|motor|motr|mercury|outboard|speed.?boat|horn|renault|master|van|car|door|"
                r"underwater|splash", 3, 600, 60),
    "ice":     (W + r"(ice|frozen|frost|glacier|snow|crunch.?snow)", r"dice|price|nice|slice|office|voice|device|police|"
                r"choice|spice|juice|notice|practice|service|ice.?cream|cube.?drink|magic|snowboard|ski", 0.3, 300, 60),
    "wood":    (W + r"(wood|timber|plank|saw|axe|chop|log|lumber|crate|barrel)", r"hollywood|log.?in|catalog|dialog|"
                r"blog|sawtooth|saw.?synth|saw.?wave|hit.?wood.?block", 0.2, 120, 40),
    "crowd":   (W + r"(crowd|crwd|walla|market|street.?amb|people|chatter|murmur|tavern|bar.?amb)", r"cheer.?stadium|"
                r"football|riot|scream", 5, 600, 60),
    "rain":    (W + r"(rain|drizzle|downpour|thunder)", r"brain|train|drain|grain|terrain|rainbow|chain|strain|"
                r"contain|explain|captain", 8, 600, 60),
    "fire":    (W + r"(fire|flame|torch|fireplace|crackl|burn|ember)", r"gun.?fire|fire.?arm|fireworks|rifle|shot|"
                r"weapon|cannon|fired", 3, 600, 80),
    "footsteps": (W + r"(footstep|foot.?step|feet|steps|walk|run.?(gravel|snow|wood|stone))", r"walkie|walkthrough|"
                  r"robot|mech|creature|monster|horse", 0.5, 120, 40),
}
BEDS = {"wind", "sea", "room", "ship", "crowd", "rain", "fire"}
GOOD_LIB = re.compile(r"cinematic|trailer|designed|transition|foley|documentary|field.?record|ambien|atmos", re.I)


# ------------------------------------------------------------------------------ database
def db():
    ROOT.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript("""
    create table if not exists zips(url text primary key, bundle text, size int, entries int, listed_at text);
    create table if not exists remote(id integer primary key, bundle text, zip_url text, path text, library text,
        csize int, usize int, method int, lho int, crc int, words text, kinds text, unique(zip_url, path));
    create table if not exists local(remote_id integer primary key, file text, src_sr int, ch int, dur real,
        peak real, rms_db real, centroid real, low_share real, segments text, licence text, fetched_at text,
        rejected text);
    create index if not exists remote_kinds on remote(kinds);
    """)
    cols = [r[1] for r in c.execute("pragma table_info(local)")]
    if "parked" not in cols:
        c.execute("alter table local add column parked text")
    return c


# ------------------------------------------------------------------------------ parked copies (optional)
REMOTE_FILE = ROOT / "remote.txt"   # one line: an rclone remote path, e.g. "gdrive:video-kit-sounds"


def rclone():
    """rclone.exe: on PATH, or where winget installs it (PATH updates only reach new shells)."""
    import glob
    import os
    import shutil
    found = shutil.which("rclone")
    if found:
        return found
    hits = glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages",
                                  "Rclone.Rclone*", "*", "rclone.exe"))
    return hits[0] if hits else "rclone"


def parked_remote():
    import os
    r = os.environ.get("KIT_SOUNDS_REMOTE") or (REMOTE_FILE.read_text().strip() if REMOTE_FILE.exists() else "")
    return r.rstrip("/") or None


def _parked(rid):
    r = db().execute("select parked from local where remote_id=?", (rid,)).fetchone()
    return bool(r and r[0])


def cmd_park(a):
    """Copy every indexed (not rejected) sound to the private remote as FLAC, so it no longer depends on Sonniss."""
    remote = a.remote or parked_remote()
    if not remote:
        print("no remote: set one up with rclone (see the kit README), then: sounds.py park --remote <name>:<folder>")
        return 1
    if a.remote:
        REMOTE_FILE.write_text(a.remote)
    c = db()
    ids = [r[0] for r in c.execute("select remote_id from local where rejected is null and parked is null")]
    done = 0
    for rid in ids[: a.limit or None]:
        wav = audio_path(rid)
        flac = CACHE / f"{rid}.flac"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "flac", str(flac)], check=True)
        r = subprocess.run([rclone(), "copyto", str(flac), f"{remote}/{rid}.flac"], capture_output=True, text=True)
        flac.unlink(missing_ok=True)
        wav.unlink(missing_ok=True)
        if r.returncode:
            print(f"{rid}: upload failed: {r.stderr.strip()[:200]}")
            continue
        c.execute("update local set parked=? where remote_id=?", (f"{remote} {datetime.now(timezone.utc).isoformat()}", rid))
        c.commit()
        done += 1
    print(f"parked {done} of {len(ids)} on {remote}")


def words_of(path):
    p = re.sub(r"([a-z])([A-Z])", r"\1 \2", path)
    p = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", p)
    return " ".join(w for w in re.split(r"[^A-Za-z0-9]+", p.lower()) if w and not w.isdigit())


def kinds_of(path):
    name = path.replace("\\", "/")
    name = re.sub(r"([a-z])([A-Z])", r"\1_\2", name)       # camelCase -> camel_Case
    name = re.sub(r"([A-Z])([A-Z][a-z])", r"\1_\2", name).lower()   # PAPRHndl -> PAPR_Hndl
    out = []
    for k, (inc, exc, *_r) in KINDS.items():
        if re.search(inc, name) and not re.search(exc, name):
            out.append(k)
    return ",".join(out)


# ------------------------------------------------------------------------------ remote zips
def _get(url, start=None, end=None, tries=4):
    for k in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        if start is not None:
            req.add_header("Range", f"bytes={start}-{end}")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if start is not None and r.status != 206:
                    raise IOError(f"server ignored the range request ({r.status})")
                return r.read()
        except (OSError, urllib.error.URLError) as exc:
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))
            last = exc  # noqa: F841


def _size(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"])


def list_zip(url):
    """Every member of a remote zip, from its central directory, with ZIP64 support."""
    size = _size(url)
    tail_len = min(size, 65536 + 22)
    tail = _get(url, size - tail_len, size - 1)
    i = tail.rfind(b"PK\x05\x06")
    if i < 0:
        raise IOError("no end-of-central-directory record")
    _, _, _, _, n_total, cd_size, cd_off, _ = struct.unpack("<4s4H2LH", tail[i:i + 22])
    if n_total == 0xFFFF or cd_size == 0xFFFFFFFF or cd_off == 0xFFFFFFFF:
        loc = tail[i - 20:i]
        if loc[:4] != b"PK\x06\x07":
            raise IOError("ZIP64 locator missing")
        z64_off = struct.unpack("<4sLQL", loc)[2]
        rec = _get(url, z64_off, z64_off + 55)
        _, _, _, _, _, _, _, n_total, cd_size, cd_off = struct.unpack("<4sQ2H2L4Q", rec)
    cd = _get(url, cd_off, cd_off + cd_size - 1)
    out, p = [], 0
    while p + 46 <= len(cd) and cd[p:p + 4] == b"PK\x01\x02":
        (_, _, _, flag, method, _, _, crc, csize, usize, nlen, elen, clen, _, _, _, lho) = \
            struct.unpack("<4s6H3L5H2L", cd[p:p + 46])
        raw = cd[p + 46:p + 46 + nlen]
        name = raw.decode("utf-8" if flag & 0x800 else "cp437", errors="replace")
        extra = cd[p + 46 + nlen:p + 46 + nlen + elen]
        q = 0
        while q + 4 <= len(extra):
            hid, hlen = struct.unpack("<2H", extra[q:q + 4])
            if hid == 1:
                vals, r = [], q + 4
                for need in (usize == 0xFFFFFFFF, csize == 0xFFFFFFFF, lho == 0xFFFFFFFF):
                    if need:
                        vals.append(struct.unpack("<Q", extra[r:r + 8])[0])
                        r += 8
                    else:
                        vals.append(None)
                usize = vals[0] if vals[0] is not None else usize
                csize = vals[1] if vals[1] is not None else csize
                lho = vals[2] if vals[2] is not None else lho
            q += 4 + hlen
        out.append({"path": name, "csize": csize, "usize": usize, "method": method, "lho": lho, "crc": crc})
        p += 46 + nlen + elen + clen
    return size, out


def read_member(row):
    """Download one member's bytes by range request, decompress, check the CRC."""
    hdr = _get(row["zip_url"], row["lho"], row["lho"] + 29)
    sig, _, _, method, _, _, _, _, _, nlen, elen = struct.unpack("<4s5H3L2H", hdr)
    if sig != b"PK\x03\x04":
        raise IOError("bad local header")
    start = row["lho"] + 30 + nlen + elen
    data = _get(row["zip_url"], start, start + row["csize"] - 1) if row["csize"] else b""
    if row["method"] == 8:
        data = zlib.decompressobj(-15).decompress(data)
    elif row["method"] != 0:
        raise IOError(f"compression method {row['method']} not supported")
    if zlib.crc32(data) & 0xFFFFFFFF != row["crc"]:
        raise IOError("CRC mismatch")
    return data


AUDIO_EXT = (".wav", ".aif", ".aiff", ".flac")


def cmd_catalog(a):
    c = db()
    years = a.years or list(BUNDLES)
    for y in years:
        for url in BUNDLES[y]:
            if not a.again and c.execute("select 1 from zips where url=?", (url,)).fetchone():
                continue
            try:
                size, members = list_zip(url)
            except Exception as exc:  # noqa: BLE001
                print(f"{y} {urllib.parse.unquote(url.rsplit('/', 1)[1])}: skipped ({exc})", flush=True)
                continue
            n = 0
            for m in members:
                if not m["path"].lower().endswith(AUDIO_EXT) or "__macosx" in m["path"].lower():
                    continue
                parts = [x for x in m["path"].replace("\\", "/").split("/") if x]
                lib = parts[-2] if len(parts) >= 2 else ""
                if len(parts) >= 3 and re.search(r"sonniss|gdc|bundle", parts[0], re.I):
                    lib = parts[1]
                elif len(parts) >= 2:
                    lib = parts[0]
                c.execute("insert or ignore into remote(bundle, zip_url, path, library, csize, usize, method, lho, crc,"
                          " words, kinds) values(?,?,?,?,?,?,?,?,?,?,?)",
                          (y, url, m["path"], lib, m["csize"], m["usize"], m["method"], m["lho"], m["crc"],
                           words_of(m["path"]), kinds_of(m["path"])))
                n += 1
            c.execute("insert or replace into zips values(?,?,?,?,?)",
                      (url, y, size, n, datetime.now(timezone.utc).isoformat()))
            c.commit()
            print(f"{y} {urllib.parse.unquote(url.rsplit('/', 1)[1])}: {n} audio files ({size / 2**30:.1f} GB zip)",
                  flush=True)
            time.sleep(0.5)
    print(c.execute("select count(*), sum(usize) from remote").fetchone())


def cmd_retag(a):
    c = db()
    rows = c.execute("select id, path from remote").fetchall()
    c.executemany("update remote set kinds=? where id=?", [(kinds_of(p), i) for i, p in rows])
    c.commit()
    print(f"retagged {len(rows)}")


# ------------------------------------------------------------------------------ fetch + measure
def _analyze(wav):
    import soundfile as sf
    x, sr = sf.read(str(wav), dtype="float32", always_2d=True)
    m = x.mean(axis=1)
    peak = float(np.max(np.abs(m)) or 1e-9)
    rms = float(np.sqrt(np.mean(m ** 2)) or 1e-9)
    win = int(sr * 0.02)
    nfr = max(1, len(m) // win)
    fr = np.sqrt((m[: nfr * win].reshape(nfr, win) ** 2).mean(axis=1) + 1e-12)
    db_ = 20 * np.log10(fr / peak)
    loud = db_ > -40
    segs, i = [], 0
    while i < nfr:                                  # split takes separated by >= 0.25 s of near-silence
        if loud[i]:
            j = i
            quiet = 0
            while j < nfr and quiet < 12:
                quiet = quiet + 1 if not loud[j] else 0
                j += 1
            end = j - quiet
            if end - i >= 2:
                seg = m[i * win:end * win]
                segs.append([round(i * win / sr, 3), round(end * win / sr, 3),
                             round(float(np.max(np.abs(seg))), 4)])
            i = j
        else:
            i += 1
    spec = np.abs(np.fft.rfft(m[: min(len(m), sr * 20)] * 1.0))
    freqs = np.fft.rfftfreq(min(len(m), sr * 20), 1 / sr)
    tot = float(spec.sum() or 1)
    return {"src_sr": sr, "ch": x.shape[1], "dur": round(len(m) / sr, 3), "peak": round(peak, 4),
            "rms_db": round(20 * np.log10(rms), 2), "centroid": round(float((spec * freqs).sum() / tot), 1),
            "low_share": round(float(spec[freqs < 200].sum() / tot), 3), "segments": segs}


def _row(c, rid):
    cur = c.execute("select * from remote where id=?", (rid,))
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _convert(data, suffix, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    src = out.with_name(out.stem + suffix.lower() + ".src")
    src.write_bytes(data)
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ar", str(SR), "-c:a", "pcm_s24le", str(out)],
                       check=True)
    finally:
        src.unlink(missing_ok=True)
    return out


def index(c, rid):
    """Download one file once, measure it and split it into takes, store only the numbers, delete the audio."""
    if c.execute("select 1 from local where remote_id=?", (rid,)).fetchone():
        return None
    row = _row(c, rid)
    tmp = CACHE / f"index-{rid}.wav"
    _convert(read_member(row), Path(row["path"]).suffix, tmp)
    try:
        m = _analyze(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    c.execute("insert into local(remote_id, file, src_sr, ch, dur, peak, rms_db, centroid, low_share, segments, "
              "licence, fetched_at, rejected) values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (rid, None, m["src_sr"], m["ch"], m["dur"], m["peak"], m["rms_db"], m["centroid"], m["low_share"],
               json.dumps(m["segments"]), LICENCE, datetime.now(timezone.utc).isoformat(), None))
    c.commit()
    return m


fetch = index   # older name


def audio_path(rid):
    """A local WAV for one sound, streamed on demand: the render cache, then the parked copy (if a remote is set up),
    then the Sonniss zip itself. clear_cache() deletes everything streamed."""
    out = CACHE / f"{rid}.wav"
    if out.exists():
        return out
    remote = parked_remote()
    if remote and _parked(rid):
        flac = CACHE / f"{rid}.flac"
        r = subprocess.run([rclone(), "copyto", f"{remote}/{rid}.flac", str(flac)], capture_output=True)
        if r.returncode == 0 and flac.exists():
            _convert(flac.read_bytes(), ".flac", out)
            flac.unlink(missing_ok=True)
            return out
    c = db()
    row = _row(c, rid)
    return _convert(read_member(row), Path(row["path"]).suffix, out)


def clear_cache():
    n = 0
    if CACHE.exists():
        for f in CACHE.glob("*"):
            if f.is_file():
                n += f.stat().st_size
                f.unlink(missing_ok=True)
    return n


def _rank(c, kind, limit):
    inc, exc, lo, hi, max_mb = KINDS[kind]
    rows = c.execute("select id, path, library, usize from remote where (','||kinds||',') like ? and usize <= ?",
                     (f"%,{kind},%", max_mb * 2**20)).fetchall()
    scored = []
    for rid, path, lib, usize in rows:
        name = path.lower()
        s = len(re.findall(inc, name))
        s += 1.5 if GOOD_LIB.search(path) else 0
        s += 1 if re.search(inc, Path(path).name.lower()) else 0     # in the file name, not just the folder
        s -= 0.5 * len(kinds_of(path).split(","))                     # ambiguous names rank lower
        scored.append((s, usize, rid, lib))
    scored.sort(key=lambda r: (-r[0], r[1]))
    pick, per_lib = [], {}
    for s, usize, rid, lib in scored:                                  # spread across libraries
        if per_lib.get(lib, 0) >= max(2, limit // 6):
            continue
        per_lib[lib] = per_lib.get(lib, 0) + 1
        pick.append(rid)
        if len(pick) >= limit:
            break
    return pick


def kept_bytes():
    return sum(f.stat().st_size for f in CACHE.rglob("*") if f.is_file()) if CACHE.exists() else 0


def cmd_pull(a):
    c = db()
    for kind in a.kinds or list(KINDS):
        per = a.per_kind if kind not in BEDS else max(4, a.per_kind // 4)
        got = c.execute("select count(*) from local l join remote r on r.id=l.remote_id where "
                        "(','||r.kinds||',') like ? and l.rejected is null", (f"%,{kind},%",)).fetchone()[0]
        need = max(0, per - got)
        n = 0
        for rid in _rank(c, kind, per * 2):
            if n >= need:
                break
            try:
                m = index(c, rid)
            except Exception as exc:  # noqa: BLE001
                print(f"  {kind} {rid}: failed ({exc})", flush=True)
                continue
            if m is None:
                continue
            n += 1
            time.sleep(0.2)
        print(f"{kind}: +{n} indexed (now {got + n})", flush=True)


def cmd_fetch(a):
    c = db()
    for rid in a.ids:
        m = index(c, rid)
        print(rid, "already indexed" if m is None else f"{m['dur']} s, {len(m['segments'])} takes")


# ------------------------------------------------------------------------------ use from the kit
_CACHE = {}


def _have(kind):
    if kind in _CACHE:
        return _CACHE[kind]
    if not DB.exists():
        _CACHE[kind] = []
        return []
    c = db()
    inc, exc, lo, hi, _ = KINDS[kind]
    rows = c.execute("select l.remote_id, l.remote_id, l.dur, l.segments, l.peak from local l join remote r on "
                     "r.id=l.remote_id where (','||r.kinds||',') like ? and l.rejected is null order by l.remote_id",
                     (f"%,{kind},%",)).fetchall()
    out = []
    for rid, f, dur, segs, peak in rows:
        segs = json.loads(segs or "[]")
        if kind in BEDS:
            if dur >= lo:
                out.append((rid, f, 0.0, dur))
            continue
        for s0, s1, p in segs:                       # each take of the right length, at least 30% of the file peak
            if lo <= s1 - s0 <= hi and p >= 0.3 * peak:
                out.append((rid, f, s0, s1))
    _CACHE[kind] = out
    return out


def _load(rid, s0=0.0, s1=None):
    import soundfile as sf
    x, sr = sf.read(str(audio_path(rid)), dtype="float32", always_2d=True)
    m = x.mean(axis=1)
    a = m[int(s0 * sr): int(s1 * sr) if s1 else None]
    return a


def available(kind):
    return kind in KINDS and bool(_have(kind))


def pick(kind, n=0, pad=0.01):
    """The n-th take of a kind (cycles, so repeated cues differ), as mono float32 at 44.1 kHz, unnormalized."""
    takes = _have(kind)
    if not takes:
        return None
    rid, f, s0, s1 = takes[(n * 7919) % len(takes)]
    a = _load(f, max(0.0, s0 - pad), s1 + 0.15)
    fade = min(len(a), int(0.012 * SR))
    if fade:
        a[-fade:] *= np.linspace(1, 0, fade)
    return a


def bed(kind, duration, n=0, xfade=2.0):
    """A real recording looped (with crossfades) to `duration` seconds, unnormalized."""
    takes = _have(kind)
    if not takes:
        return None
    rid, f, _, _ = takes[n % len(takes)]
    src = _load(f)
    need = int(duration * SR)
    xf = int(xfade * SR)
    if len(src) <= 2 * xf:
        src = np.tile(src, int(np.ceil((need + xf) / max(1, len(src)))) + 1)
    out = np.zeros(need + len(src), np.float32)
    pos, start = 0, int(min(len(src) * 0.1, 5 * SR))       # skip the first seconds (often a fade or handling noise)
    piece = src[start:]
    ramp = np.linspace(0, 1, xf, dtype=np.float32)
    while pos < need:
        seg = piece.copy()
        if pos:
            seg[:xf] *= ramp
        seg[-xf:] *= ramp[::-1]
        out[pos:pos + len(seg)] += seg
        pos += len(seg) - xf
    return out[:need]


# ------------------------------------------------------------------------------ review
def cmd_search(a):
    c = db()
    q = "select r.id, r.bundle, r.library, r.path, r.usize, l.dur, l.rejected from remote r left join local l on " \
        "l.remote_id=r.id where 1"
    args = []
    for w in a.words:
        q += " and (r.words like ? or r.path like ?)"
        args += [f"%{w.lower()}%", f"%{w}%"]
    if a.kind:
        q += " and (','||r.kinds||',') like ?"
        args.append(f"%,{a.kind},%")
    if a.have:
        q += " and l.remote_id is not null"
    q += f" limit {int(a.limit)}"
    for rid, y, lib, path, usize, dur, rej in c.execute(q, args):
        print(f"{rid:>7} {y} {'KEPT ' if dur else '     '}{'REJ ' if rej else ''}{usize / 2**20:6.1f}MB  {path}")


def cmd_stats(a):
    c = db()
    tot = c.execute("select count(*), sum(usize) from remote").fetchone()
    print(f"catalogue: {tot[0]} audio files, {(tot[1] or 0) / 2**30:.0f} GB in {c.execute('select count(*) from zips').fetchone()[0]} zips")
    for k in KINDS:
        n = c.execute("select count(*) from remote where (','||kinds||',') like ?", (f"%,{k},%",)).fetchone()[0]
        h = c.execute("select count(*) from local l join remote r on r.id=l.remote_id where (','||r.kinds||',') like ?"
                      " and l.rejected is null", (f"%,{k},%",)).fetchone()[0]
        print(f"  {k:10} {n:6} in catalogue, {h:3} indexed, {len(_have(k)):3} usable takes")
    print(f"indexed: {c.execute('select count(*) from local').fetchone()[0]}, parked online: "
          f"{c.execute('select count(*) from local where parked is not null').fetchone()[0]} "
          f"({parked_remote() or 'no remote set'}); render cache now {kept_bytes() / 2**20:.0f} MB")


def cmd_reject(a):
    c = db()
    for rid in a.ids:
        c.execute("update local set rejected=? where remote_id=?", (a.why or "rejected on review", rid))
    c.commit()


def cmd_sheet(a):
    """Spectrogram tiles of every usable take of a kind, labelled with ids, for a visual review."""
    from PIL import Image, ImageDraw
    takes = _have(a.kind)[: a.limit]
    if not takes:
        print("nothing kept for", a.kind)
        return
    tw, th, cols = 300, 120, 5
    rows = (len(takes) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols, (th + 18) * rows), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    for k, (rid, f, s0, s1) in enumerate(takes):
        x = _load(f, s0, min(s1, s0 + 12))
        nfft, hop = 1024, max(64, len(x) // tw)
        frames = [np.abs(np.fft.rfft(x[i:i + nfft] * np.hanning(min(nfft, len(x[i:i + nfft]))), nfft))
                  for i in range(0, max(1, len(x) - nfft), hop)][:tw]
        if not frames:
            continue
        sp = 20 * np.log10(np.array(frames).T[:400] + 1e-6)
        sp = np.clip((sp - sp.max() + 70) / 70, 0, 1)[::-1]
        img = Image.fromarray((sp * 255).astype(np.uint8)).resize((tw, th))
        sheet.paste(Image.merge("RGB", (img, img.point(lambda v: v * 0.8), img.point(lambda v: v * 0.5))),
                    ((k % cols) * tw, (k // cols) * (th + 18)))
        name = Path(c_path(rid)).name[:38]
        d.text(((k % cols) * tw + 3, (k // cols) * (th + 18) + th + 2), f"{rid} {s1 - s0:.1f}s {name}", fill=(220, 220, 220))
    out = ROOT / f"sheet-{a.kind}.png"
    sheet.save(out)
    print(out)


def c_path(rid):
    return db().execute("select path from remote where id=?", (rid,)).fetchone()[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("catalog")
    p.add_argument("--years", nargs="*")
    p.add_argument("--again", action="store_true")
    sub.add_parser("retag")
    sub.add_parser("stats")
    p = sub.add_parser("search")
    p.add_argument("words", nargs="*")
    p.add_argument("--kind")
    p.add_argument("--have", action="store_true")
    p.add_argument("--limit", default=40)
    p = sub.add_parser("pull")
    p.add_argument("--kinds", nargs="*")
    p.add_argument("--per-kind", type=int, default=24)
    p = sub.add_parser("fetch")
    p.add_argument("ids", nargs="+", type=int)
    p = sub.add_parser("park")
    p.add_argument("--remote")
    p.add_argument("--limit", type=int)
    sub.add_parser("clear-cache")
    p = sub.add_parser("reject")
    p.add_argument("ids", nargs="+", type=int)
    p.add_argument("--why")
    p = sub.add_parser("sheet")
    p.add_argument("kind")
    p.add_argument("--limit", type=int, default=40)
    a = ap.parse_args()
    {"catalog": cmd_catalog, "retag": cmd_retag, "stats": cmd_stats, "search": cmd_search, "pull": cmd_pull,
     "fetch": cmd_fetch, "reject": cmd_reject, "sheet": cmd_sheet, "park": cmd_park,
     "clear-cache": lambda a: print(f"freed {clear_cache() / 2**20:.0f} MB")}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
