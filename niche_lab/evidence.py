"""Bundle evidence the lab collected into one compact record per curated concept, for reviewers.

Video analyses (ephemeral/analysis/*.json, from `python -m niche_lab.analyze`) add measured pacing and
audio, local transcripts and AI frame notes; the videos themselves were deleted after analysis.

The scout report is the hub: it says which videos and channels belong to which concept. Everything
else (channel histories, comments, transcripts, watch notes) is linked to a concept through those IDs.
Bundles carry raw public records and human notes only: nothing here scores, ranks or derives metrics.
Collected YouTube data is ephemeral: refresh or delete it within 30 days, and never commit it.
"""

import csv
import json
from pathlib import Path

MAX_VIDEOS = 24
MAX_COMMENTS = 15
COMMENT_CHARS = 300
TRANSCRIPT_CHARS = 2500
MAX_ANALYSES = 8
MAX_TRANSCRIPTS = 4
MAX_UPLOADS = 10


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def watch_url(video):
    return "https://www.youtube.com/watch?v=" + video


def _scout_videos(entry):
    from .scout import subscribers

    small_max = (entry.get("sample") or {}).get("small_max_subscribers", 10_000)
    for v in entry.get("videos", []):
        sn = v.get("snippet", {})
        subs = subscribers(entry.get("channels", {}).get(sn.get("channelId")))
        yield {
            "video": v.get("id"),
            "url": watch_url(v.get("id", "")),
            "title": sn.get("title"),
            "channel": sn.get("channelTitle"),
            "channel_id": sn.get("channelId"),
            "published": (sn.get("publishedAt") or "")[:10] or None,
            "views": _int(v.get("statistics", {}).get("viewCount")),
            "channel_subscribers": subs,
            "small_channel": None if subs is None else subs < small_max,
            "duration": v.get("contentDetails", {}).get("duration"),
            "query": entry.get("query"),
            "order": entry.get("order"),
            "search_length": entry.get("duration"),
            "as_of": entry.get("as_of"),
        }


def _leads(external):
    out = {}
    q = (external.get("questions") or {}).get("questions") or []
    if q:
        out["questions"] = [{"title": x.get("title"), "url": x.get("link")} for x in q[:8]]
    w = (external.get("crossref") or {}).get("works") or []
    if w:
        out["papers"] = [
            {
                "title": (x.get("title") or [None])[0] if isinstance(x.get("title"), list) else x.get("title"),
                "url": "https://doi.org/" + x["DOI"] if x.get("DOI") else None,
            }
            for x in w[:8]
        ]
    return out


def _transcript_text(data):
    if data.get("segments"):
        return " ".join(s.get("text", "").strip() for s in data["segments"])
    return data.get("text", "")


def load_collected(folder):
    """Return {concept_id: bundle}. Unknown files are ignored; a folder with no scout report is an error."""
    folder = Path(folder)
    scouts = sorted(folder.glob("scout*.json"))
    if not scouts:
        raise ValueError(f"No scout*.json in {folder}; run: python -m niche_lab scout --out {folder}")

    bundles, video_owner, channel_owner = {}, {}, {}
    for path in scouts:
        report = _read_json(path)
        for row in report.get("concepts", []):
            cid = row.get("concept", {}).get("id")
            if not cid:
                continue
            b = bundles.setdefault(
                cid,
                {
                    "note": "Raw public YouTube metadata snapshots and human notes gathered by the lab. "
                    "Search samples are biased and small; missing data is unknown, not zero.",
                    "videos": [],
                    "research_leads": {},
                    "channel_histories": [],
                    "comments": [],
                    "transcript_excerpts": [],
                    "watch_notes": [],
                    "video_analyses": [],
                    "sources": [],
                },
            )
            seen = {v["video"] for v in b["videos"]}
            for entry in row.get("youtube", []):
                if entry.get("status") != "ok":
                    continue
                for v in _scout_videos(entry):
                    if v["video"] and v["video"] not in seen and len(b["videos"]) < MAX_VIDEOS:
                        seen.add(v["video"])
                        b["videos"].append(v)
                        video_owner.setdefault(v["video"], set()).add(cid)
                        if v["channel_id"]:
                            channel_owner.setdefault(v["channel_id"], set()).add(cid)
            b["research_leads"] = _leads(row.get("external", {})) or b["research_leads"]
            b["sources"].append(path.name)

    for path in sorted(folder.glob("history*.json")):
        report = _read_json(path)
        videos = {v.get("id"): v for v in report.get("videos", [])}
        for ch in report.get("channels", []):
            uploads = [videos[i] for i in ch.get("sample_upload_ids", []) if i in videos]
            uploads.sort(key=lambda v: v.get("snippet", {}).get("publishedAt", ""), reverse=True)
            record = {
                "channel_id": ch.get("id"),
                "title": ch.get("snippet", {}).get("title"),
                "channel_created": (ch.get("snippet", {}).get("publishedAt") or "")[:10] or None,
                "subscribers": _int(ch.get("statistics", {}).get("subscriberCount")),
                "total_videos": _int(ch.get("statistics", {}).get("videoCount")),
                "uploads_sampled": len(uploads),
                "sample_truncated": ch.get("sample_truncated"),
                "recent_uploads": [
                    {
                        "url": watch_url(v.get("id", "")),
                        "title": v.get("snippet", {}).get("title"),
                        "published": (v.get("snippet", {}).get("publishedAt") or "")[:10] or None,
                        "views": _int(v.get("statistics", {}).get("viewCount")),
                    }
                    for v in uploads[:MAX_UPLOADS]
                ],
                "as_of": report.get("as_of"),
            }
            for cid in channel_owner.get(ch.get("id"), ()):
                bundles[cid]["channel_histories"].append(record)
                bundles[cid]["sources"].append(path.name)

    for path in sorted(folder.glob("comments*.json")):
        report = _read_json(path)
        video = report.get("video")
        comments = [
            {
                "text": (c.get("textOriginal") or c.get("textDisplay") or "")[:COMMENT_CHARS],
                "likes": c.get("likeCount"),
                "replies": c.get("reply_count"),
            }
            for c in report.get("comments", [])[:MAX_COMMENTS]
        ]
        for cid in video_owner.get(video, ()):
            bundles[cid]["comments"].append(
                {"url": watch_url(video), "order": report.get("order"), "as_of": report.get("as_of"), "sample": comments}
            )
            bundles[cid]["sources"].append(path.name)

    tdir = folder / "transcripts"
    for path in sorted(tdir.glob("*.json")) if tdir.is_dir() else []:
        video = path.stem
        if video not in video_owner:
            continue
        text = _transcript_text(_read_json(path)).strip()
        for cid in video_owner[video]:
            if text and len(bundles[cid]["transcript_excerpts"]) < MAX_TRANSCRIPTS:
                bundles[cid]["transcript_excerpts"].append(
                    {"url": watch_url(video), "characters": len(text), "opening": text[:TRANSCRIPT_CHARS]}
                )
                bundles[cid]["sources"].append("transcripts/" + path.name)

    adir = folder / "analysis"
    for path in sorted(adir.glob("*.json")) if adir.is_dir() else []:
        a = _read_json(path)
        video = a.get("video")
        targets = video_owner.get(video, set()) | ({(a.get("context") or {}).get("concept_id")} & set(bundles))
        record = {
            "url": a.get("url"),
            "title": (a.get("context") or {}).get("title"),
            "measurements": {k: v for k, v in (a.get("measurements") or {}).items() if k != "method"},
            "method": (a.get("measurements") or {}).get("method"),
            "transcript": {
                k: v for k, v in (a.get("transcript") or {}).items() if k in ("language", "words", "words_per_spoken_minute", "opening")
            }
            or None,
            "ai_frame_notes": (a.get("ai_notes") or {}).get("notes"),
            "analyzed_at": a.get("analyzed_at"),
        }
        for cid in targets:
            if len(bundles[cid]["video_analyses"]) < MAX_ANALYSES:
                bundles[cid]["video_analyses"].append(record)
                bundles[cid]["sources"].append("analysis/" + path.name)

    for path in sorted(folder.glob("watch-notes*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                note = {k: v.strip() for k, v in r.items() if k and v and v.strip()}
                targets = {note.get("concept_id")} & set(bundles) or video_owner.get(note.get("video_id"), set())
                for cid in targets:
                    bundles[cid]["watch_notes"].append(note)
                    bundles[cid]["sources"].append(path.name)

    for b in bundles.values():
        b["sources"] = sorted(set(b["sources"]))
    return bundles


def summarize(bundle):
    """Short human-readable count line for reports."""
    parts = [
        (len(bundle.get("videos", [])), "videos"),
        (sum(v.get("small_channel") is True for v in bundle.get("videos", [])), "from small channels"),
        (len(bundle.get("channel_histories", [])), "channel histories"),
        (sum(len(c["sample"]) for c in bundle.get("comments", [])), "comments"),
        (len(bundle.get("transcript_excerpts", [])), "transcripts"),
        (len(bundle.get("watch_notes", [])), "watch notes"),
        (len(bundle.get("video_analyses", [])), "video analyses"),
    ]
    return ", ".join(f"{n} {label}" for n, label in parts if n)


def evidence_urls(bundle):
    """URLs inside a bundle: the lab's own records, so a reviewer may cite them."""
    urls = set()
    for v in (bundle or {}).get("videos", []):
        urls.add(v["url"])
    for h in (bundle or {}).get("channel_histories", []):
        if h.get("channel_id"):
            urls.add("https://www.youtube.com/channel/" + h["channel_id"])
        urls.update(u["url"] for u in h.get("recent_uploads", []))
    for key in ("comments", "transcript_excerpts", "video_analyses"):
        urls.update(x["url"] for x in (bundle or {}).get(key, []))
    for n in (bundle or {}).get("watch_notes", []):
        if n.get("video_url"):
            urls.add(n["video_url"])
    for items in ((bundle or {}).get("research_leads") or {}).values():
        urls.update(x["url"] for x in items if x.get("url"))
    return urls
