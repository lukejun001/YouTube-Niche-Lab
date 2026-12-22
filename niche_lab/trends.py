"""Google Trends downloads: is YouTube search interest in a niche rising or falling?

Google Trends has no open API, so the user opens a ready-made link (YouTube Search filter, five years), presses the
download button, and a chat imports the CSV. Nothing here contacts Google.

What the numbers are: 0-100, relative to the highest point in THAT download. So a term's direction over time is
meaningful, and terms in one download can be compared, but levels from different downloads cannot, and none of them is
a search count. The file does not say whether it covers YouTube or web search, so the importer has to be told.

Interest never passes a gate on its own; it informs reviews and dossiers. Kept in state/trends/trends.json (the
user's own Trends downloads, not YouTube API data, so no 30-day limit).
"""

import csv
import io
import json
import re
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from .concepts import concepts

STORE = Path("state/trends/trends.json")
PER_LINK = 5  # Google Trends compares at most five terms
MAX_BYTES = 2_000_000
STEP = 0.20  # a change under 20% is called flat
MIN_LEVEL = 5  # below this the 0-100 whole-number rounding drowns any change
OLD_DAYS = 90
DOWNLOAD_NAMES = ("multiTimeline*.csv", "time_series*.csv")

# Short, common searches: the scouting queries are too specific for Trends to have data on.
TERMS = {
    "evolution-games": "game theory", "city-lab": "urban planning", "infrastructure-race": "power grid",
    "shipping-puzzle": "container ship", "animal-senses": "bird migration", "economic-islands": "economics explained",
    "data-mysteries": "data visualization", "design-evolution": "engineering design", "language-lab": "linguistics",
    "visual-riddles": "physics puzzle", "map-counterfactual": "alternate history",
    "ecosystem-rules": "ecosystem simulation", "everyday-algorithms": "algorithms", "tiny-world-fiction": "worldbuilding",
    "material-microscope": "materials science", "consumer-choices": "behavioral economics", "audio-world": "acoustics",
    "micro-history": "history documentary", "puzzle-economy": "economy game", "portfolio-show": "stock market challenge",
    "weather-visual": "weather radar", "machines-inside": "how machines work", "food-lab": "food science",
    "map-incentives": "geography explained",
}


def _norm(text):
    return " ".join(re.sub(r"\((?:topic|search term)\)", " ", str(text).lower()).split())


def load(path=STORE):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"terms": data.get("terms") or {}, "series": data.get("series") or []}


def niche_terms(data=None):
    """{normalised term: concept id}: built-in terms, each niche's name and searches, then the user's own matches."""
    out = {}
    for c in concepts():
        for t in (TERMS.get(c["id"]), c["name"], c.get("query_a"), c.get("query_b")):
            if t:
                out.setdefault(_norm(t), c["id"])
    return out | ((data or {}).get("terms") or {})


def link(terms):
    return "https://trends.google.com/trends/explore?" + urlencode(
        {"date": "today 5-y", "gprop": "youtube", "q": ",".join(terms)}, quote_via=quote, safe=",")  # "+" means OR in Trends


def links(ids=None, path=STORE, alone=False):
    """Ready-made Trends links covering the given niches (default: those without a YouTube trend yet)."""
    data = load(path)
    known = {c["id"]: c for c in concepts()}
    unknown = sorted(set(ids or ()) - set(known))
    if unknown:
        raise ValueError(f"Unknown niches {unknown}; see list_concepts")
    if not ids:
        have = {s["concept"] for s in data["series"] if s["property"] == "youtube"}
        ids = [i for i in known if i not in have]
    rows = [(i, (TERMS.get(i) or known[i]["name"]).replace(",", " ").lower()) for i in ids]
    size = 1 if alone else PER_LINK
    return [{"niches": [i for i, _ in g], "terms": [t for _, t in g], "url": link([t for _, t in g])}
            for g in (rows[k:k + size] for k in range(0, len(rows), size))]


def _day(cell):
    m = re.match(r"\s*(\d{4})-(\d{2})(?:-(\d{2}))?(?!\d)", cell)
    try:
        return date(int(m[1]), int(m[2]), int(m[3] or 1)) if m else None
    except ValueError:
        return None


def _value(cell):
    cell = cell.strip()
    if cell.startswith("<"):
        return 0.5  # "<1": some interest, too little to round to 1
    try:
        v = float(cell)
    except ValueError:
        return None
    return v if 0 <= v <= 100 else None


def parse(text):
    """An "Interest over time" CSV -> [{"term", "geo", "points": [(date, value)]}]. ValueError if it isn't one."""
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    first = next((i for i, r in enumerate(rows) if len(r) > 1 and _day(r[0])), None)
    if not first or len(rows[first - 1]) < 2:
        raise ValueError("not an \"Interest over time\" CSV from Google Trends (use the download button on that chart)")
    out = []
    for col, name in enumerate(rows[first - 1][1:], 1):
        points = {}
        for r in rows[first:]:
            d, v = _day(r[0]), _value(r[col]) if col < len(r) else None
            if d and v is not None:
                points.setdefault(d, []).append(v)  # hourly downloads: average per day
        if not points:
            continue  # an isPartial flag or an empty column
        m = re.fullmatch(r"(.*?):\s*\((.*)\)\s*", name)
        out.append({"term": (m[1] if m else name).strip(), "geo": m[2] if m else None,
                    "points": [(d, round(statistics.mean(v), 1)) for d, v in sorted(points.items())]})
    if not out:
        raise ValueError("the CSV has no interest values")
    return out


def direction(points, downloaded):
    """Rising, falling or flat. Compares the last 13 weeks with the same weeks a year earlier (so seasons cancel out)
    when the download is long enough, otherwise the latest quarter of it with the rest."""
    if len(points) > 1:
        step = min((b[0] - a[0]).days for a, b in zip(points, points[1:]))
        step = 28 if step >= 28 else step
        if points[-1][0] + timedelta(days=step) > downloaded:
            points = points[:-1]  # the current week or month is unfinished and always looks like a drop
    if len(points) < 8:
        return {"direction": "too short", "basis": None, "recent": None, "before": None, "change": None}
    end = points[-1][0]

    def window(shift):
        stop = end - timedelta(days=shift)
        return [v for d, v in points if stop - timedelta(days=91) < d <= stop]
    recent, before = window(0), window(364)
    if len(before) >= 3 and len(before) >= 0.8 * len(recent):
        basis = "same weeks a year earlier"
    else:
        cut = len(points) - max(2, len(points) // 4)
        recent, before = [v for _, v in points[cut:]], [v for _, v in points[:cut]]
        basis = "earlier in the download (seasons not removed)"
    r, b = statistics.mean(recent), statistics.mean(before)
    out = {"basis": basis, "recent": round(r, 1), "before": round(b, 1), "change": None}
    if max(r, b) < MIN_LEVEL:
        return out | {"direction": "too little interest"}
    if b < 1:
        return out | {"direction": "rising"}  # from almost nothing: a percentage would be meaningless
    change = r / b - 1
    return out | {"change": round(change, 2),
                  "direction": "rising" if change >= STEP else "falling" if change <= -STEP else "flat"}


def recent_downloads(folder=None, days=2, now=None):
    """Trends CSVs that reached the Downloads folder in the last `days` days, oldest first."""
    folder = Path(folder or Path.home() / "Downloads")
    oldest = (now or datetime.now(timezone.utc)).timestamp() - days * 86400
    found = {p for pattern in DOWNLOAD_NAMES for p in folder.glob(pattern) if p.stat().st_mtime >= oldest}
    return sorted(found, key=lambda p: p.stat().st_mtime)


def _read(path):
    path = Path(path).expanduser()
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("too large for a Trends download")
    raw = path.read_bytes()
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")


def import_files(paths, youtube_search, matches=None, path=STORE):
    """Read Trends CSVs into the store. `matches` maps a term in the file to a niche id, for terms the lab doesn't
    know. Returns {"stored": [...], "unmatched": [terms], "errors": [...]}."""
    if not isinstance(youtube_search, bool):
        raise ValueError("Say whether the download used the YouTube Search filter (youtube_search true or false)")
    data = load(path)
    known = {c["id"] for c in concepts()}
    for term, cid in (matches or {}).items():
        if cid not in known:
            raise ValueError(f"Unknown niche {cid}; see list_concepts")
        data["terms"][_norm(term)] = cid
    lookup, prop = niche_terms(data), "youtube" if youtube_search else "web"
    store = {(s["concept"], _norm(s["term"]), s["geo"], s["property"]): s for s in data["series"]}
    stored, unmatched, errors = [], [], []
    for p in paths:
        try:
            columns = parse(_read(p))
            downloaded = datetime.fromtimestamp(Path(p).expanduser().stat().st_mtime).date()
        except (OSError, ValueError, csv.Error) as exc:
            errors.append(f"{Path(p).name}: {exc}")
            continue
        for col in columns:
            cid = lookup.get(_norm(col["term"]))
            if not cid:
                unmatched.append(col["term"])
                continue
            row = {"concept": cid, "term": col["term"], "geo": col["geo"], "property": prop,
                   "downloaded": downloaded.isoformat(), "from": col["points"][0][0].isoformat(),
                   "to": col["points"][-1][0].isoformat(), "compared_with": [c["term"] for c in columns if c is not col],
                   **direction(col["points"], downloaded)}
            key = (cid, _norm(col["term"]), col["geo"], prop)
            old = store.get(key)
            if old and old["downloaded"] > row["downloaded"]:
                continue  # an older file never replaces a newer one
            store[key] = row
            stored.append(row)
    if stored or matches:
        data["series"] = list(store.values())
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"stored": stored, "unmatched": list(dict.fromkeys(unmatched)), "errors": errors}


def for_concept(data, concept_id):
    """One niche's trends, YouTube before web, newest first."""
    rows = sorted((s for s in data["series"] if s["concept"] == concept_id), key=lambda s: s["downloaded"], reverse=True)
    return sorted(rows, key=lambda s: s["property"] != "youtube")


def sentence(s, today=None):
    """One plain line about one stored trend."""
    where = "YouTube searches" if s["property"] == "youtube" else "Google web searches (not YouTube)"
    text = f"{where} for \"{s['term']}\" ({s['geo'] or 'region not stated'}): **{s['direction']}**"
    if s["change"] is not None:
        text += f", {s['change']:+.0%} against {s['basis']}"
    elif s["direction"] == "rising":
        text += ", up from almost nothing"
    elif s["direction"] == "too little interest":
        text += (" to judge next to " + ", ".join(s["compared_with"]) + "; download it on its own"
                 if s["compared_with"] else " to judge; try a broader term")
    age = ((today or date.today()) - date.fromisoformat(s["downloaded"])).days
    return text + f" (downloaded {s['downloaded']}{', getting old' if age > OLD_DAYS else ''})"
