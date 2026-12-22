"""Download free CC0 assets from Poly Haven (polyhaven.com) into assets/_kit/assets3d/.

    python assets/_kit/polyhaven.py                 # everything the pond scene needs
    python assets/_kit/polyhaven.py fir_tree_01     # one asset (type looked up)

Uses the public API (api.polyhaven.com), no account. Every file is logged with its URL, size and licence
in assets3d/SOURCES.md. Files already present (same size) are skipped, so it is safe to run again.
"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

KIT = os.path.dirname(os.path.abspath(__file__))
DEST = os.path.join(KIT, "assets3d")
API = "https://api.polyhaven.com"
UA = {"User-Agent": "video-kit-asset-fetch/1.0"}

# what blender_pro.py's pond scene uses: (asset id, resolution, format)
POND = [
    ("winter_lake_01", "2k", "hdr"),          # HDRI: frozen lake at dawn
    ("snow_02", "1k", "blend"),               # ground snow
    ("snow_field_aerial", "1k", "blend"),     # snow on the ice
    ("fir_sapling_medium", "1k", "blend"),    # full-size fir/pine models are 275-630 MB each; saplings
    ("fir_sapling", "1k", "blend"),           # scaled up read as trees at a distance in haze
    ("tree_stump_01", "1k", "blend"),
    ("boulder_01", "1k", "blend"),
    ("wooden_axe", "1k", "blend"),
    ("handsaw_wood", "1k", "blend"),
    ("wooden_bucket_01", "1k", "blend"),
    ("wooden_crate_01", "1k", "blend"),
]


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def _files(asset):
    return json.loads(_get(f"{API}/files/{asset}"))


def _save(url, path, size):
    if os.path.exists(path) and os.path.getsize(path) == size:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = _get(url)
    with open(path, "wb") as f:
        f.write(data)
    return True


def fetch(asset, res="1k", fmt="blend"):
    """Download one asset; returns [(relative path, url, bytes)]."""
    files = _files(asset)
    folder = os.path.join(DEST, asset)
    got = []
    if fmt in ("hdr", "exr"):
        entry = files["hdri"][res][fmt]
        name = f"{asset}_{res}.{fmt}"
        _save(entry["url"], os.path.join(folder, name), entry["size"])
        got.append((f"{asset}/{name}", entry["url"], entry["size"]))
        return got
    entry = files[fmt][res][fmt]
    name = os.path.basename(entry["url"])
    _save(entry["url"], os.path.join(folder, name), entry["size"])
    got.append((f"{asset}/{name}", entry["url"], entry["size"]))
    for rel, inc in (entry.get("include") or {}).items():
        _save(inc["url"], os.path.join(folder, rel), inc["size"])
        got.append((f"{asset}/{rel}", inc["url"], inc["size"]))
    return got


def write_sources(rows):
    total = sum(r[2] for r in rows)
    lines = ["# Downloaded 3D assets", "",
             "All from [Poly Haven](https://polyhaven.com), licence **CC0** (public domain; no attribution required, "
             "credit given anyway). Fetched by `polyhaven.py`.", "",
             f"Total: {total / 1e6:.1f} MB in {len(rows)} files.", "",
             "| File | Size | Source URL | Licence |", "|---|---|---|---|"]
    lines += [f"| `{p}` | {s / 1e6:.2f} MB | {u} | CC0 |" for p, u, s in rows]
    os.makedirs(DEST, exist_ok=True)
    with open(os.path.join(DEST, "SOURCES.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return total


def main():
    wanted = POND
    if len(sys.argv) > 1:
        wanted = []
        for a in sys.argv[1:]:
            kind = json.loads(_get(f"{API}/info/{a}")).get("type")
            wanted.append((a, "2k", "hdr") if kind == 0 else (a, "1k", "blend"))
    rows = []
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda w: (w[0], fetch(*w)), wanted))
    for asset, got in results:
        rows += got
        print(f"{asset}: {len(got)} file(s), {sum(g[2] for g in got) / 1e6:.1f} MB")
    # keep earlier downloads listed too
    listed = {r[0] for r in rows}
    old = os.path.join(DEST, "SOURCES.md")
    if os.path.exists(old):
        for line in open(old, encoding="utf-8"):
            if line.startswith("| `"):
                p, s, u = [c.strip() for c in line.strip("|\n").split("|")][:3]
                p = p.strip("`")
                if p not in listed and os.path.exists(os.path.join(DEST, p)):
                    rows.append((p, u, int(float(s.split()[0]) * 1e6)))
    total = write_sources(rows)
    print(f"total {total / 1e6:.1f} MB -> {DEST}")


if __name__ == "__main__":
    main()
