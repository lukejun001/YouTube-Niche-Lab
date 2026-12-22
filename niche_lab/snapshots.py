"""Evidence that accumulates over weeks, within YouTube's 30-day rule for API data.

Every pipeline run archives its scout output into ephemeral/snapshots/<UTC time>/. Reading all snapshots
together gives more videos and channels than any single run (the "date" query surfaces new uploads every
day) and each video's public view count at several dates.

YouTube API data must be refreshed or deleted within 30 days, so `prune` deletes snapshots, comment and
history files older than that, and strips API fields (titles, counts) from older video analyses while
keeping the lab's own measurements and notes. Conclusions the lab draws (gate results, reviews) are ours
and kept in state/.

Nothing here scores or ranks channels: newcomer breakouts are raw records that pass plain thresholds on
public fields, listed so a person or chatbot can inspect them. "Views gained between snapshots" is simple
arithmetic on API data alone.
"""

import json
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

RETENTION_DAYS = 30
API_CONTEXT_FIELDS = ("title", "channel", "channel_subscribers", "views", "published")


def _parse(ts):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def archive(ephemeral="ephemeral", now=None):
    """Copy the current scout*.json into a new dated snapshot folder. Returns the folder or None."""
    ephemeral = Path(ephemeral)
    files = sorted(ephemeral.glob("scout*.json"))
    if not files:
        return None
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H%M%S")
    folder = ephemeral / "snapshots" / stamp
    folder.mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copy2(f, folder / f.name)
    return folder


def prune(ephemeral="ephemeral", days=RETENTION_DAYS, now=None, output=None):
    """Delete API data older than `days`; strip API fields from older analyses. Reports in `output` that quote
    YouTube records (dossiers, gates, report, performance) are deleted too if no run has refreshed them.
    Returns what changed."""
    ephemeral = Path(ephemeral)
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    removed, scrubbed = [], []
    snaps = ephemeral / "snapshots"
    for folder in sorted(snaps.iterdir()) if snaps.is_dir() else []:
        try:
            when = datetime.strptime(folder.name, "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue  # not ours
        if when < cutoff:
            shutil.rmtree(folder)
            removed.append(str(folder))
    old = cutoff.timestamp()
    reddit_cutoff = (now - timedelta(days=2)).timestamp()  # Reddit recommends deleting stored content within 48 hours
    for f in ephemeral.glob("reddit*.json"):
        if f.stat().st_mtime < reddit_cutoff:
            f.unlink()
            removed.append(str(f))
    for pattern in ("scout*.json", "comments-*.json", "history*.json", "discovery.json", "performance.json",
                    "activity.json", "markets.json"):
        for f in ephemeral.glob(pattern):
            if f.stat().st_mtime < old:
                f.unlink()
                removed.append(str(f))
    for f in (ephemeral / "analysis").glob("*.json") if (ephemeral / "analysis").is_dir() else []:
        try:
            a = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        when = _parse(a.get("analyzed_at"))
        ctx = a.get("context") or {}
        if when and when < cutoff and any(k in ctx for k in API_CONTEXT_FIELDS):
            a["context"] = {k: v for k, v in ctx.items() if k not in API_CONTEXT_FIELDS}
            t = a.get("transcript") or {}
            if str(t.get("route", "")).startswith(("captions", "exports")):
                t.pop("opening", None)  # YouTube's caption text; our own measurements stay
            a["api_fields_removed_at"] = now.isoformat(timespec="seconds")
            f.write_text(json.dumps(a, indent=2, ensure_ascii=False), encoding="utf-8")
            scrubbed.append(str(f))
    if output:
        out = Path(output)
        for pattern in ("ideas/*.md", "gates.json", "gates.md", "report.json", "report.html", "review-packet.json"):
            for f in out.glob(pattern):
                if f.stat().st_mtime < old:
                    f.unlink()
                    removed.append(str(f))
    return {"removed": removed, "scrubbed": scrubbed}


def _snapshot_files(ephemeral):
    ephemeral = Path(ephemeral)
    snaps = ephemeral / "snapshots"
    files = [f for d in sorted(snaps.iterdir()) if d.is_dir() for f in sorted(d.glob("scout*.json"))] if snaps.is_dir() else []
    return files or sorted(ephemeral.glob("scout*.json"))


def observations(ephemeral="ephemeral"):
    """Every video seen in any snapshot: {video_id: record}, with its view counts over time."""
    videos = {}
    for f in _snapshot_files(ephemeral):
        try:
            report = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for row in report.get("concepts", []):
            cid = row.get("concept", {}).get("id")
            for entry in row.get("youtube", []):
                if entry.get("status") != "ok":
                    continue
                as_of = entry.get("as_of") or report.get("as_of")
                for v in entry.get("videos", []):
                    sn = v.get("snippet", {})
                    ch = entry.get("channels", {}).get(sn.get("channelId"), {})
                    stats = ch.get("statistics", {})
                    subs = None if stats.get("hiddenSubscriberCount") else _int(stats.get("subscriberCount"))
                    rec = videos.setdefault(v.get("id"), {
                        "video": v.get("id"), "url": "https://www.youtube.com/watch?v=" + str(v.get("id")),
                        "title": sn.get("title"), "channel": sn.get("channelTitle"), "channel_id": sn.get("channelId"),
                        "published": sn.get("publishedAt"), "concepts": set(), "search_orders": set(), "views_over_time": [],
                        "channel_created": None, "channel_subscribers": None,
                    })
                    rec["concepts"].add(cid)
                    rec["search_orders"].add(entry.get("order") or "unknown")
                    views = _int(v.get("statistics", {}).get("viewCount"))
                    if views is not None and as_of and not any(t == as_of for t, _ in rec["views_over_time"]):
                        rec["views_over_time"].append((as_of, views))
                    rec["channel_created"] = ch.get("snippet", {}).get("publishedAt") or rec["channel_created"]
                    # Latest snapshot wins for everything below (files are read oldest first).
                    st = v.get("statistics", {})
                    rec["likes"], rec["comments"] = _int(st.get("likeCount")), _int(st.get("commentCount"))
                    rec["features"] = v.get("features") or rec.get("features") or {}
                    rec["duration"] = v.get("contentDetails", {}).get("duration") or rec.get("duration")
                    rec["channel_country"] = ch.get("snippet", {}).get("country") or rec.get("channel_country")
                    rec["channel_videos"] = _int(stats.get("videoCount"))
                    rec["channel_views"] = _int(stats.get("viewCount"))
                    if subs is not None:
                        rec["channel_subscribers"] = subs  # latest snapshot wins (files are read oldest first)
    for rec in videos.values():
        rec["views_over_time"].sort()
        rec["concepts"] = sorted(c for c in rec["concepts"] if c)
        rec["search_orders"] = sorted(rec["search_orders"])
        series = rec["views_over_time"]
        rec["views"] = series[-1][1] if series else None
        if len(series) >= 2:
            first, last = series[0], series[-1]
            span = (_parse(last[0]) - _parse(first[0])).total_seconds() / 86400 if _parse(first[0]) and _parse(last[0]) else 0
            rec["views_gained"] = {"from": first[0][:10], "to": last[0][:10], "views": last[1] - first[1],
                                   "days": round(span, 1)}
    return videos


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def picked_by_views(video):
    """Found only by a search sorted by views: a hit by construction, so it must not count towards typical results."""
    return video.get("search_orders") == ["viewCount"]


def newcomer_breakouts(videos, concept_id, max_subscribers=10_000, max_channel_age_days=365,
                       min_views=20_000, window_days=90, now=None):
    """Videos in a concept from newcomer channels (few subscribers OR a young channel) that passed `min_views`
    within `window_days` of upload. Plain thresholds on public fields; records are listed, not scored."""
    now = now or datetime.now(timezone.utc)
    hits = []
    for v in videos.values():
        if concept_id not in v["concepts"] or v.get("views") is None:
            continue
        published, created = _parse(v.get("published")), _parse(v.get("channel_created"))
        if not published or (now - published).days > window_days:
            continue
        young = created is not None and (published - created).days <= max_channel_age_days
        small = v.get("channel_subscribers") is not None and v["channel_subscribers"] < max_subscribers
        if (young or small) and v["views"] >= min_views:
            hits.append({k: v.get(k) for k in ("video", "url", "title", "channel", "channel_id", "published", "views",
                                                "channel_subscribers", "channel_created", "views_gained")}
                        | {"why": ", ".join(x for x, ok in (("young channel", young), ("small channel", small)) if ok)})
    hits.sort(key=lambda h: h["published"] or "", reverse=True)
    return hits


def coverage(ephemeral="ephemeral"):
    """How much evidence has accumulated: snapshots, their date range, videos and channels seen."""
    files = _snapshot_files(ephemeral)
    folders = sorted({f.parent.name for f in files if f.parent.name != Path(ephemeral).name})
    videos = observations(ephemeral)
    return {"snapshots": len(folders), "first": folders[0] if folders else None, "last": folders[-1] if folders else None,
            "videos_seen": len(videos), "channels_seen": len({v["channel_id"] for v in videos.values()}),
            "checked_at": time.strftime("%Y-%m-%d")}
