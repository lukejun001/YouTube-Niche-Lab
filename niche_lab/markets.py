"""Other-language markets: is a niche crowded in English but open in Spanish, Portuguese, German...?

AI narration and dubbing make a second language cheap, so a niche that is crowded in English may still be open
elsewhere. Each run probes a few (niche, language) pairs with one YouTube search each (100 units), using a search
a native speaker would type (written by a chat in task translate_queries, kept in state/markets/queries.json,
our own text), with relevanceLanguage set. Every probe records plain counts: results, distinct channels,
videos actually in that language, newcomer breakouts (the same thresholds as English) and the median views per
day of the results (a simple calculation YouTube's guide accepts).

One search is a small, search-biased sample: compare languages roughly, never as market sizes. Probes are
YouTube data and are dropped after 30 days (ephemeral/markets.json); pairs rotate, never-probed first.
"""

import json
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .concepts import concepts
from .snapshots import RETENTION_DAYS, _parse, newcomer_breakouts, picked_by_views
from .vidstats import calculations, features

LANGUAGES = {"es": "Spanish", "pt": "Portuguese", "de": "German", "fr": "French", "it": "Italian",
             "hi": "Hindi", "ja": "Japanese", "ko": "Korean", "id": "Indonesian", "tr": "Turkish",
             "ru": "Russian", "ar": "Arabic", "pl": "Polish", "nl": "Dutch", "vi": "Vietnamese"}
QUERIES = Path("state/markets/queries.json")


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def check_languages(languages):
    languages = list(dict.fromkeys(str(x).strip().lower() for x in languages or ()))
    unknown = [x for x in languages if x not in LANGUAGES]
    if unknown or len(languages) > 6:
        raise ValueError(f"Up to 6 languages from {sorted(LANGUAGES)}; unknown: {unknown}")
    return languages


def load_queries(path=QUERIES):
    return _read(path, {}) or {}


def save_queries(updates, path=QUERIES):
    """Merge {concept_id: {language: search}}. Returns how many searches were stored."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("queries must be {concept_id: {language_code: search}}")
    known = {c["id"] for c in concepts()}
    data = load_queries(path)
    stored = 0
    for cid, by_lang in updates.items():
        if cid not in known:
            raise ValueError(f"Unknown concept {cid}")
        if not isinstance(by_lang, dict):
            raise ValueError(f"{cid}: expected {{language_code: search}}")
        for lang, query in by_lang.items():
            query = str(query or "").strip()
            if lang not in LANGUAGES:
                raise ValueError(f"Unknown language {lang}")
            if not 3 <= len(query) <= 100:
                raise ValueError(f"{cid}/{lang}: a search is 3-100 characters")
            data.setdefault(cid, {})[lang] = query
            stored += 1
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return stored


def missing(languages, path=QUERIES):
    """Concept ids that lack a search in at least one of `languages`."""
    data = load_queries(path)
    return [c["id"] for c in concepts() if any(lang not in data.get(c["id"], {}) for lang in languages)]


def load(ephemeral="ephemeral"):
    return _read(Path(ephemeral) / "markets.json", {"probes": []}) or {"probes": []}


def pairs(languages, queries, data, priority=None):
    """(concept, language) pairs with a search, never probed first, then oldest; niches further along first."""
    priority = priority or {}
    last = {}
    for p in data.get("probes", []):
        key = (p["concept"], p["language"])
        last[key] = max(last.get(key, ""), p.get("as_of", ""))
    out = [(cid, lang) for cid in queries for lang in languages if lang in queries[cid]
           and any(c["id"] == cid for c in concepts())]
    return sorted(out, key=lambda k: (k in last, last.get(k, ""), -priority.get(k[0], 0)))


def probe(client, concept_id, language, query, goal=None, days=90):
    goal = goal or {}
    r = client.search(query, days=days, pages=1, order="relevance", language=language)
    vids, vpd, in_language = {}, [], 0
    for v in r["videos"]:
        sn, st = v.get("snippet", {}), v.get("statistics", {})
        ch = r["channels"].get(sn.get("channelId"), {})
        cs = ch.get("statistics", {})
        f = features(v)
        in_language += str(f.get("language") or "").lower().startswith(language)
        views = _int(st.get("viewCount"))
        calc = calculations(views, None, None, sn.get("publishedAt"), r["as_of"])
        if calc["views_per_day"] is not None and (calc["age_days"] or 0) >= 7:
            vpd.append(calc["views_per_day"])
        vids[v["id"]] = {
            "video": v["id"], "url": "https://www.youtube.com/watch?v=" + v["id"], "title": sn.get("title"),
            "channel": sn.get("channelTitle"), "channel_id": sn.get("channelId"), "published": sn.get("publishedAt"),
            "concepts": [concept_id], "views": views, "channel_created": ch.get("snippet", {}).get("publishedAt"),
            "channel_subscribers": None if cs.get("hiddenSubscriberCount") else _int(cs.get("subscriberCount")),
        }
    hits = newcomer_breakouts(vids, concept_id, goal.get("newcomer_max_subscribers", 10_000),
                              goal.get("newcomer_max_channel_age_days", 365), goal.get("breakout_views", 20_000), days)
    return {"concept": concept_id, "language": language, "query": query, "as_of": r["as_of"],
            "results": len(vids), "channels": len({v["channel_id"] for v in vids.values()}),
            "in_language": in_language, "more_results": r.get("more_results"),
            "median_views_per_day": round(statistics.median(vpd), 1) if vpd else None,
            "newcomer_breakouts": hits[:6], "newcomer_breakout_count": len(hits)}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def run(ephemeral, client, languages, probes, goal=None, queries_path=QUERIES, priority=None, log=print, now=None):
    """Probe up to `probes` pairs and write ephemeral/markets.json. Returns a summary line."""
    path = Path(ephemeral) / "markets.json"
    data = load(ephemeral)
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=RETENTION_DAYS)).isoformat()
    data["probes"] = [p for p in data.get("probes", []) if p.get("as_of", "") >= cutoff]  # API data: 30 days
    queries = load_queries(queries_path)
    done = 0
    for cid, lang in pairs(languages, queries, data, priority)[:probes]:
        try:
            result = probe(client, cid, lang, queries[cid][lang], goal)
        except Exception as exc:  # quota or network: stop, keep what we have
            log(f"    market probe stopped at {cid}/{lang}: {str(exc)[:160]}")
            break
        data["probes"] = [p for p in data["probes"] if (p["concept"], p["language"]) != (cid, lang)] + [result]
        done += 1
    data["as_of"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    covered = len({(p["concept"], p["language"]) for p in data["probes"]})
    return f"{done} language probes this run; {covered} niche-language pairs within 30 days"


def for_concept(data, concept_id):
    """Latest probe per language for one niche."""
    latest = {}
    for p in data.get("probes", []):
        if p["concept"] == concept_id and p.get("as_of", "") >= latest.get(p["language"], {}).get("as_of", ""):
            latest[p["language"]] = p
    return [latest[k] for k in sorted(latest)]


def english_baseline(seen, concept_id, now=None):
    """The same counts for the English searches of one niche (all snapshots), for a rough comparison."""
    now = now or datetime.now(timezone.utc)
    vpd = []
    # Videos found only by the views-sorted search would inflate the median; the probes sort by relevance.
    mine = [v for v in seen.values() if concept_id in v["concepts"] and not picked_by_views(v)]
    for v in mine:
        pub = _parse(v.get("published"))
        if pub and v.get("views") is not None and (now - pub).days >= 7:
            vpd.append(v["views"] / max((now - pub).total_seconds() / 86400, 1))
    return {"videos": len(mine), "channels": len({v["channel_id"] for v in mine}),
            "median_views_per_day": round(statistics.median(vpd), 1) if vpd else None}
