"""Find and log pictures and clips for an episode, with the licence recorded for every file.

    python assets/_kit/source.py search <episode> "ice harvesting 19th century" [--from commons,wikimedia,loc,nasa,openverse]
    python assets/_kit/source.py get <episode> <candidate-number> [--name ice-harvest.jpg]
    python assets/_kit/source.py clip <episode> <file-or-url> --in 12.0 --out 18.5 --name storm.mp4 \
            --purpose "we analyse this broadcast's claim on screen"            # fair use: needs approval
    python assets/_kit/source.py approve <episode> storm.mp4 --by "your name"
    python assets/_kit/source.py list <episode>

Everything lands in <episode>/media/ and media/sources.json. The renderer stamps "NOT CLEARED" on any
photo or footage without a cleared entry, and the credits go into metadata.md for the description.

Free-to-use first: searches return only public domain, CC0, CC BY and CC BY-SA (marked: share-alike
asks that the video carry the same licence), so a monetised video can use them with credit. Non-commercial
(NC) and no-derivatives (ND) works are skipped.

Fair use is decided case by case, not by clip length. `clip` records your reason (what the video says
*about* this footage), caps the clip at 15 s by default, and leaves it uncleared until a person approves it.
Content ID can still claim fair-use clips. This is a record-keeping tool, not legal advice.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = "video-kit-media-sourcing/0.1 (local research tool)"
OK_LICENCES = {"public_domain", "cc0", "cc_by", "cc_by_sa"}


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _json(url):
    return json.loads(_get(url).decode("utf-8"))


def _basis(text):
    u = (text or "").lower()
    if "creativecommons.org" in u:                       # a licence URL
        if "/publicdomain/zero" in u:
            return "cc0"
        if "/publicdomain/" in u:
            return "public_domain"
        if "-nc" in u:
            return "non_commercial"
        if "-nd" in u:
            return "no_derivatives"
        if "/by-sa/" in u:
            return "cc_by_sa"
        if "/by/" in u:
            return "cc_by"
    t = (text or "").lower().replace("-", " ")
    if "nc" in t.split() or "noncommercial" in t or "non commercial" in t:
        return "non_commercial"
    if " nd" in f" {t}" or "noderiv" in t or "no derivatives" in t:
        return "no_derivatives"
    if "cc0" in t or "cc zero" in t:
        return "cc0"
    if "public domain" in t or t.strip() in ("pd", "pdm") or "no known restrictions" in t or "no known copyright" in t:
        return "public_domain"
    if "by sa" in t or "by_sa" in t:
        return "cc_by_sa"
    if "cc by" in t or t.strip().startswith("by"):
        return "cc_by"
    return "unknown"


def _strip(html):
    return re.sub(r"<[^>]+>", "", html or "").strip()


# ---------------------------------------------------------------------------- sources
def commons(q, n):
    url = ("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "generator": "search", "gsrsearch": f"filetype:bitmap {q}", "gsrnamespace": 6,
        "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 2400,
        "format": "json"}))
    data = _json(url)
    if "error" in data:
        raise RuntimeError(data["error"].get("info", "API error"))
    out = []
    for p in (data.get("query", {}).get("pages", {}) or {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "")
        author = _strip(md.get("Artist", {}).get("value", ""))[:80]
        out.append({"source": "Wikimedia Commons", "title": p.get("title", "").replace("File:", ""),
                    "page": ii.get("descriptionurl"), "url": ii.get("thumburl") or ii.get("url"),
                    "width": ii.get("thumbwidth") or ii.get("width"), "height": ii.get("thumbheight") or ii.get("height"),
                    "licence": lic, "basis": _basis(lic), "author": author or "unknown"})
    return out


def loc(q, n):
    url = "https://www.loc.gov/photos/?" + urllib.parse.urlencode({"q": q, "fo": "json", "c": n})
    out = []
    for r in _json(url).get("results", [])[:n]:
        imgs = r.get("image_url") or []
        if not imgs:
            continue
        rights = " ".join(r.get("rights", []) if isinstance(r.get("rights"), list) else [r.get("rights") or ""])
        if not rights and r.get("url"):
            # the search listing has no rights note; the item page does (rights_advisory)
            try:
                item = _json(r["url"].rstrip("/") + "/?fo=json").get("item", {})
                adv = item.get("rights_advisory") or item.get("rights") or []
                rights = " ".join(adv if isinstance(adv, list) else [adv])
                time.sleep(0.3)
            except Exception:
                rights = ""
        out.append({"source": "Library of Congress", "title": (r.get("title") or "")[:120], "page": r.get("url"),
                    "url": imgs[-1].split("#")[0], "width": None, "height": None,
                    "licence": rights[:120] or "check the item page", "basis": _basis(rights),
                    "author": ", ".join(r.get("contributor", [])[:2]) if isinstance(r.get("contributor"), list) else "unknown"})
    return out


def nasa(q, n):
    url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode({"q": q, "media_type": "image"})
    out = []
    for it in _json(url).get("collection", {}).get("items", [])[:n]:
        d = (it.get("data") or [{}])[0]
        link = next((l["href"] for l in it.get("links", []) if l.get("rel") == "preview"), None)
        if not link:
            continue
        out.append({"source": "NASA Image Library", "title": d.get("title", "")[:120],
                    "page": f"https://images.nasa.gov/details/{d.get('nasa_id')}",
                    "url": link.replace("~thumb", "~large"), "width": None, "height": None,
                    "licence": "NASA media guidelines (generally not copyrighted; no endorsement implied)",
                    "basis": "public_domain", "author": d.get("center") or "NASA"})
    return out


def openverse(q, n, source=None):
    params = {"q": q, "license_type": "commercial,modification", "page_size": n}
    if source:
        params["source"] = source
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(params)
    out = []
    for r in _json(url).get("results", []):
        lic = f"{r.get('license', '')} {r.get('license_version', '')}".strip()
        basis = {"pdm": "public_domain", "cc0": "cc0", "by": "cc_by", "by-sa": "cc_by_sa"}.get(r.get("license"), _basis(lic))
        out.append({"source": f"Openverse ({r.get('source')})", "title": (r.get("title") or "")[:120],
                    "page": r.get("foreign_landing_url"), "url": r.get("url"), "width": r.get("width"),
                    "height": r.get("height"), "licence": f"CC {lic.upper()}" if basis.startswith("cc_by") else lic,
                    "basis": basis, "author": r.get("creator") or "unknown"})
    return out


def commons_via_openverse(q, n):
    """Wikimedia Commons through Openverse's index (used when Commons search is busy)."""
    return openverse(q, n, source="wikimedia")


def archive(q, n):
    """Internet Archive films from curated public-domain collections (Prelinger, FedFlix US government films, Universal
    Newsreels, NASA) that carry an explicit licence. Self-uploaded items are skipped: anyone can tag those CC."""
    query = (f"({q}) AND mediatype:movies AND licenseurl:* AND collection:(prelinger OR fedflix OR "
             f"universal_newsreels OR nasa OR prelinger_library)")
    url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(
        [("q", query), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "date"), ("fl[]", "licenseurl"),
         ("fl[]", "creator"), ("rows", n * 2), ("output", "json")])
    out = []
    try:
        docs = _json(url).get("response", {}).get("docs", [])
    except Exception as exc:  # noqa: BLE001 - archive.org search often returns 502 under load
        print(f"archive.org search failed ({exc}); try again in a minute")
        return out
    for r in docs:
        lic = r.get("licenseurl") or ""
        if not re.search(r"publicdomain|/zero/|/by/|/by-sa/", lic) or re.search(r"-nc|-nd", lic):
            continue
        try:
            files = _json(f"https://archive.org/metadata/{r['identifier']}").get("files", [])
            time.sleep(0.3)
        except Exception:
            continue
        vids = [f for f in files if f.get("name", "").lower().endswith(".mp4")]
        if not vids:
            continue
        best = max(vids, key=lambda f: int(f.get("size") or 0) if int(f.get("size") or 0) < 600 * 2**20 else 0)
        creator = r.get("creator")
        out.append({"source": "Internet Archive", "title": f"{r.get('title', '')[:110]} ({str(r.get('date', ''))[:4]})",
                    "page": f"https://archive.org/details/{r['identifier']}",
                    "url": f"https://archive.org/download/{r['identifier']}/{urllib.parse.quote(best['name'])}",
                    "width": None, "height": None, "licence": lic, "basis": _basis(lic),
                    "author": (", ".join(creator) if isinstance(creator, list) else creator) or "unknown"})
        if len(out) >= n:
            break
    return out


SOURCES = {"commons": commons, "loc": loc, "nasa": nasa, "openverse": openverse, "wikimedia": commons_via_openverse,
           "archive": archive}


# ---------------------------------------------------------------------------- records
def media_dir(ep):
    d = Path(ep).resolve() / "media"
    d.mkdir(exist_ok=True)
    return d


def load(ep):
    p = media_dir(ep) / "sources.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save(ep, data):
    (media_dir(ep) / "sources.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def credit_line(c):
    lic = {"public_domain": "public domain", "cc0": "CC0"}.get(c["basis"], c["licence"])
    return f"{c['title'][:60]} | {c['author'][:40]} | {c['source']} | {lic}"


def cmd_search(a):
    found = []
    for name in a.sources.split(","):
        try:
            got = SOURCES[name](a.query, a.n)
        except Exception as exc:                 # one source failing should not stop the others
            print(f"! {name}: {exc}")
            continue
        found += got
        time.sleep(0.5)
    keep = [c for c in found if c["basis"] in OK_LICENCES and c.get("url")]
    skipped = len(found) - len(keep)
    (media_dir(a.episode) / "candidates.json").write_text(json.dumps(keep, indent=2, ensure_ascii=False), encoding="utf-8")
    for i, c in enumerate(keep):
        sa = "  (share-alike)" if c["basis"] == "cc_by_sa" else ""
        size = f"{c['width']}x{c['height']}" if c.get("width") else "size ?"
        print(f"[{i}] {c['title'][:70]}\n     {c['source']} | {c['basis']}{sa} | {size} | {c['page']}")
    print(f"{len(keep)} usable, {skipped} skipped (non-commercial, no-derivatives or unclear licence). "
          f"Saved to media/candidates.json")


def cmd_get(a):
    cands = json.loads((media_dir(a.episode) / "candidates.json").read_text(encoding="utf-8"))
    c = cands[a.number]
    ext = Path(urllib.parse.urlparse(c["url"]).path).suffix.lower() or ".jpg"
    name = a.name or re.sub(r"[^a-z0-9]+", "-", c["title"].lower()).strip("-")[:50] + ext
    data = _get(c["url"], timeout=120)
    (media_dir(a.episode) / name).write_bytes(data)
    rec = load(a.episode)
    rec[name] = {"basis": c["basis"], "licence": c["licence"], "source": c["source"], "page": c["page"],
                 "url": c["url"], "author": c["author"], "title": c["title"], "credit": credit_line(c),
                 "bytes": len(data), "added": datetime.now(timezone.utc).isoformat()}
    save(a.episode, rec)
    print(f"saved media/{name} ({len(data) // 1024} KB), {c['basis']}; credit: {rec[name]['credit']}")


def cmd_clip(a):
    if not a.purpose or len(a.purpose.split()) < 4:
        sys.exit("--purpose must say what the video says about this footage (fair use needs a reason)")
    length = a.out - a.inp
    if length <= 0 or length > a.max:
        sys.exit(f"clip length {length:.1f} s is outside 0-{a.max:.0f} s (raise --max only with a reason)")
    d = media_dir(a.episode)
    name = a.name or f"clip-{int(time.time())}.mp4"
    src = a.source
    tmp = None
    if re.match(r"https?://", src):
        tmp = d / f"_dl-{int(time.time())}"
        tmp.mkdir()
        sections = f"*{max(0.0, a.inp - 1):.2f}-{a.out + 1:.2f}"
        subprocess.run([sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist", "--retries", "0",
                        "-f", "bv*[height<=1080]+ba/b[height<=1080]", "--download-sections", sections,
                        "--force-keyframes-at-cuts", "-o", str(tmp / "src.%(ext)s"), "--", src], check=True)
        files = list(tmp.glob("src.*"))
        if not files:
            sys.exit("download failed")
        src, offset = str(files[0]), max(0.0, a.inp - 1)
    else:
        offset = 0.0
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-ss", f"{a.inp - offset:.3f}",
                    "-t", f"{length:.3f}", "-i", src, "-c:v", "libx264", "-crf", "16", "-an", str(d / name)],
                   check=True)
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)
    rec = load(a.episode)
    rec[name] = {"basis": "fair_use", "purpose": a.purpose, "source": a.source, "in": a.inp, "out": a.out,
                 "seconds": round(length, 2), "credit": a.credit or f"Source: {a.source}", "approved_by": None,
                 "added": datetime.now(timezone.utc).isoformat()}
    save(a.episode, rec)
    print(f"saved media/{name} ({length:.1f} s). NOT CLEARED until approved: "
          f"python assets/_kit/source.py approve {a.episode} {name} --by \"<name>\"")


def cmd_approve(a):
    rec = load(a.episode)
    if a.file not in rec:
        sys.exit(f"{a.file} is not in media/sources.json")
    rec[a.file]["approved_by"] = a.by
    rec[a.file]["approved_at"] = datetime.now(timezone.utc).isoformat()
    save(a.episode, rec)
    print(f"{a.file}: approved by {a.by}")


def cmd_list(a):
    for name, r in load(a.episode).items():
        state = "cleared" if (r["basis"] != "fair_use" or r.get("approved_by")) else "NOT CLEARED"
        print(f"{name:32} {r['basis']:14} {state:12} {r.get('credit', '')[:80]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("episode")
    s.add_argument("query")
    s.add_argument("--from", dest="sources", default="commons,wikimedia,loc,openverse",
                   help="commons (Wikimedia search), wikimedia (Commons via Openverse), loc, nasa, openverse, archive (films)")
    s.add_argument("-n", type=int, default=10)
    g = sub.add_parser("get")
    g.add_argument("episode")
    g.add_argument("number", type=int)
    g.add_argument("--name")
    c = sub.add_parser("clip")
    c.add_argument("episode")
    c.add_argument("source", help="local file or URL")
    c.add_argument("--in", dest="inp", type=float, required=True)
    c.add_argument("--out", type=float, required=True)
    c.add_argument("--name")
    c.add_argument("--purpose", required=True)
    c.add_argument("--credit")
    c.add_argument("--max", type=float, default=15.0)
    p = sub.add_parser("approve")
    p.add_argument("episode")
    p.add_argument("file")
    p.add_argument("--by", required=True)
    li = sub.add_parser("list")
    li.add_argument("episode")
    a = ap.parse_args()
    {"search": cmd_search, "get": cmd_get, "clip": cmd_clip, "approve": cmd_approve, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    main()
