"""Find niches outside the curated list, from data. Three free sources:

  comment requests   viewers asking for videos ("can you make one about...", "part 2", "do X next") in the
                     comments the pipeline collects (YouTube API data: kept 30 days)
  reader neighbours  Wikipedia clickstream (monthly, CC0): which articles readers of each subject open next,
                     i.e. adjacent topics with real curiosity behind them (kept; not YouTube data)
  probes             a few budgeted YouTube searches per run on the most promising unprobed topics, recording
                     newcomer breakouts there (API data: kept 30 days)

Output: ephemeral/discovery.json, merged across runs. A chatbot reads candidates and promotes good ones to
concepts (state/concepts-extra.json), which every later run then scouts like the curated 24.
"""

import gzip
import io
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .catalog import SUBJECTS
from .concepts import concepts
from .snapshots import RETENTION_DAYS, newcomer_breakouts, observations

UA = {"User-Agent": "NicheLab/0.5 (research prototype)"}
REQUEST = re.compile(
    r"(can|could|would|will) you (please )?(make|do|cover|explain|talk about|show)|"
    r"(please|pls) (make|do|cover|explain)|you should (make|do|cover|explain)|"
    r"(next|another) (video|episode) (on|about)|part 2|would love (a|to see)|"
    r"(make|do) (a|one) (video|episode) (on|about)|video idea|suggestion:",
    re.I,
)
CLICKSTREAM = "https://dumps.wikimedia.org/other/clickstream/{m}/clickstream-enwiki-{m}.tsv.gz"
SKIP_ARTICLES = re.compile(r"^(Main_Page|Special:|Wikipedia:|File:|Help:|Portal:|Template:|Category:|Talk:|List_of_)")


def _now():
    return datetime.now(timezone.utc)


def load(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"comment_requests": [], "neighbours": {}, "probes": []}


def save(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data["as_of"] = _now().isoformat(timespec="seconds")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------- comment requests ----------

def comment_requests(ephemeral="ephemeral", per_video=5):
    """Comments that ask for a video, linked to the concepts whose scout sample held that video."""
    ephemeral = Path(ephemeral)
    seen = observations(ephemeral)
    out = []
    for f in sorted(ephemeral.glob("comments-*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        vid = data.get("video")
        hits = 0
        for c in data.get("comments", []):
            text = " ".join(str(c.get("textOriginal") or c.get("textDisplay") or "").split())
            if REQUEST.search(text) and 15 <= len(text) <= 600:
                out.append({"video": vid, "url": f"https://www.youtube.com/watch?v={vid}", "text": text[:300],
                            "likes": c.get("likeCount", 0), "concepts": (seen.get(vid) or {}).get("concepts", [])})
                hits += 1
                if hits >= per_video:
                    break
    out.sort(key=lambda r: r["likes"] or 0, reverse=True)
    return out


# ---------- Wikipedia clickstream ----------

def articles_for(items=None, opener=urllib.request.urlopen, cache=None):
    """Wikipedia article titles for the lab's subjects and concepts (concepts resolved by keyless search)."""
    cache = Path(cache or "state/discovery/articles.json")
    known = json.loads(cache.read_text(encoding="utf-8")) if cache.is_file() else {}
    titles = {s[0]: s[1] for s in SUBJECTS}
    for c in items if items is not None else concepts():
        key = "concept:" + c["id"]
        if key not in known:
            q = urllib.parse.urlencode({"action": "opensearch", "search": c["subject"], "limit": 1, "format": "json"})
            try:
                with opener(urllib.request.Request("https://en.wikipedia.org/w/api.php?" + q, headers=UA), timeout=15) as r:
                    res = json.load(r)
                known[key] = res[1][0] if len(res) > 1 and res[1] else None
            except (OSError, ValueError, IndexError):
                continue
            time.sleep(0.2)
        if known.get(key):
            titles[key] = known[key]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(known, indent=2, ensure_ascii=False), encoding="utf-8")
    return {name: t.replace(" ", "_") for name, t in titles.items() if t}


def latest_month(now=None):
    """Clickstream for month M is published early in month M+1."""
    first = (now or _now()).replace(day=1)
    return (first - timedelta(days=1)).strftime("%Y-%m")


def clickstream(articles, month=None, opener=urllib.request.urlopen, top=12, timeout=900):
    """Stream one month's English clickstream (about 450 MB compressed), keeping only links out of `articles`.
    Returns {article: [(next_article, clicks), ...]}; nothing else is stored."""
    month = month or latest_month()
    wanted = set(articles)
    out = defaultdict(Counter)
    req = urllib.request.Request(CLICKSTREAM.format(m=month), headers=UA)
    started = time.monotonic()
    with opener(req, timeout=60) as r, gzip.GzipFile(fileobj=r) as gz:
        for raw in io.TextIOWrapper(gz, encoding="utf-8", errors="replace"):
            prev, _, rest = raw.partition("\t")
            if prev not in wanted:
                continue
            parts = rest.rstrip("\n").split("\t")
            if len(parts) == 3 and parts[1] == "link" and not SKIP_ARTICLES.match(parts[0]):
                out[prev][parts[0]] += int(parts[2]) if parts[2].isdigit() else 0
            if time.monotonic() - started > timeout:
                raise TimeoutError("clickstream download took too long; try next run")
    return {a: out[a].most_common(top) for a in out}


def neighbours(path="state/discovery/clickstream.json", articles=None, opener=urllib.request.urlopen, now=None):
    """Monthly reader-neighbour topics, cached in state/ (Wikipedia data, CC0). Downloads at most once a month."""
    path = Path(path)
    cached = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    month = latest_month(now)
    if cached.get("month") == month:
        return cached, False
    articles = articles or articles_for(opener=opener)
    by_title = clickstream(list(articles.values()), month, opener=opener)
    data = {"month": month, "source": CLICKSTREAM.format(m=month),
            "neighbours": {name: by_title.get(title, []) for name, title in articles.items()}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data, True


# ---------- probes ----------

def topics_to_probe(data, neighbour_data, limit):
    probed = {p["topic"].lower() for p in data.get("probes", [])}
    known = {c["name"].lower() for c in concepts()} | {s[0].lower() for s in SUBJECTS}
    counts, hubs = Counter(), Counter()
    links_by_subject = (neighbour_data or {}).get("neighbours", {})
    for links in links_by_subject.values():
        hubs.update({article for article, _ in links})
    for name, links in links_by_subject.items():
        for article, clicks in links:
            topic = article.replace("_", " ")
            # Hub articles that many subjects lead to ("Science", "Mind") are too broad to be a niche.
            if hubs[article] >= 3 or "(" in topic or topic.lower() in probed or topic.lower() in known:
                continue
            counts[topic] += clicks
    return [t for t, _ in counts.most_common(limit)]


def probe(client, topic, days=90, cfg=None):
    """One YouTube search (about 100 units) for a candidate topic; newcomer breakouts among the results."""
    cfg = cfg or {}
    r = client.search(f"{topic} explained", days=days, pages=1, order="relevance")
    as_of = r["as_of"]
    vids = {}
    for v in r["videos"]:
        sn = v.get("snippet", {})
        ch = r["channels"].get(sn.get("channelId"), {})
        stats = ch.get("statistics", {})
        vids[v["id"]] = {
            "video": v["id"], "url": "https://www.youtube.com/watch?v=" + v["id"], "title": sn.get("title"),
            "channel": sn.get("channelTitle"), "channel_id": sn.get("channelId"), "published": sn.get("publishedAt"),
            "concepts": ["probe"], "views": _int(v.get("statistics", {}).get("viewCount")),
            "channel_created": ch.get("snippet", {}).get("publishedAt"),
            "channel_subscribers": None if stats.get("hiddenSubscriberCount") else _int(stats.get("subscriberCount")),
        }
    hits = newcomer_breakouts(vids, "probe", cfg.get("newcomer_max_subscribers", 10_000),
                              cfg.get("newcomer_max_channel_age_days", 365), cfg.get("breakout_views", 20_000), days)
    return {"topic": topic, "query": f"{topic} explained", "as_of": as_of, "results": len(vids),
            "newcomer_breakouts": hits[:8]}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def run(ephemeral="ephemeral", client=None, probes=4, use_clickstream=True, cfg=None, log=print, opener=urllib.request.urlopen,
        store="state/discovery"):
    """One discovery pass. Returns a short summary; details in ephemeral/discovery.json."""
    path = Path(ephemeral) / "discovery.json"
    data = load(path)
    cutoff = (_now() - timedelta(days=RETENTION_DAYS)).isoformat()
    data["probes"] = [p for p in data.get("probes", []) if p.get("as_of", "") >= cutoff]  # API data: 30 days
    data["comment_requests"] = comment_requests(ephemeral)
    neighbour_data, fresh = None, False
    if use_clickstream:
        try:
            neighbour_data, fresh = neighbours(Path(store) / "clickstream.json", opener=opener,
                                               articles=articles_for(opener=opener, cache=Path(store) / "articles.json"))
        except (OSError, ValueError, TimeoutError) as exc:
            log(f"    clickstream skipped: {exc}")
    if neighbour_data:
        data["neighbours"] = {"month": neighbour_data["month"], "by_subject": neighbour_data["neighbours"]}
    done = 0
    if client is not None and probes:
        for topic in topics_to_probe(data, neighbour_data, probes):
            try:
                data["probes"].append(probe(client, topic, cfg=cfg))
                done += 1
            except Exception as exc:  # quota or network: stop probing, keep what we have
                log(f"    probe stopped at {topic!r}: {str(exc)[:160]}")
                break
    save(data, path)
    return (f"{len(data['comment_requests'])} comment requests, "
            f"{sum(len(v) for v in (data.get('neighbours') or {}).get('by_subject', {}).values())} reader-neighbour links"
            f"{' (new month)' if fresh else ''}, {done} new probes ({len(data['probes'])} within 30 days)")


def candidates(ephemeral="ephemeral", top=15):
    """Candidate niches for a chatbot: probed topics with newcomer breakouts first, then requests and neighbours."""
    data = load(Path(ephemeral) / "discovery.json")
    probed = sorted(data.get("probes", []), key=lambda p: len(p.get("newcomer_breakouts", [])), reverse=True)
    return {
        "probed_topics": [{"topic": p["topic"], "newcomer_breakouts": len(p["newcomer_breakouts"]),
                           "examples": [{k: h[k] for k in ("title", "url", "views", "channel_subscribers", "why")}
                                        for h in p["newcomer_breakouts"][:3]], "as_of": p["as_of"][:10]}
                          for p in probed[:top]],
        "comment_requests": data.get("comment_requests", [])[:top],
        "reader_neighbours": {k: v[:5] for k, v in list((data.get("neighbours") or {}).get("by_subject", {}).items())[:top]},
    }
