"""Run a diverse, bounded research sample; no derived YouTube market scores."""

from datetime import datetime, timezone
from pathlib import Path
import json, re
from .html_report import esc, page
from .concepts import concepts
from .independent import Questions, Crossref
from .sources import SourceError
from .vidstats import features


KEEP = 12


def plan_searches(concept, turn):
    """The searches for one concept on one run, long videos first so a spent quota costs them last.

    Plain searches return mostly Shorts, whose hours do not count towards the watch-hour goal, so every run also
    asks for long videos by views. YouTube takes one length band per search (medium 4-20 minutes, long over 20),
    so the band and wording rotate over four turns. Newest uploads are searched every third turn to save quota.
    """
    band = ("medium", "long")[turn % 2]
    wording = ("query_a", "query_b")[turn // 2 % 2]
    plan = [(concept[wording], "viewCount", band), (concept["query_a"], "relevance", None)]
    if turn % 3 == 0:
        plan.append((concept["query_b"], "date", None))
    return plan


def subscribers(channel):
    """Public subscriber count, or None when hidden or missing (unknown, never zero)."""
    stats = (channel or {}).get("statistics", {})
    if stats.get("hiddenSubscriberCount"):
        return None
    try:
        return int(stats["subscriberCount"])
    except (KeyError, TypeError, ValueError):
        return None


def pick_sample(videos, channels, keep=KEEP, small_max=10_000, small_share=0.5):
    """Choose up to `keep` videos, reserving a share for channels below `small_max` public subscribers.

    Search order favors established winners; reserving slots for small channels shows what a
    newcomer's uploads look like, including weak ones. Selection only: nothing is scored or ranked.
    Returns the chosen videos (in the API's order) and a description of how they were chosen.
    """
    def small(v):
        subs = subscribers(channels.get(v.get("snippet", {}).get("channelId")))
        return subs is not None and subs < small_max

    quota = round(keep * small_share)
    chosen = [i for i, v in enumerate(videos) if small(v)][:quota]
    rest = [i for i in range(len(videos)) if i not in chosen][: keep - len(chosen)]
    picked = sorted(chosen + rest)
    return [videos[i] for i in picked], {
        "returned": len(videos),
        "kept": len(picked),
        "small_channel_kept": sum(small(videos[i]) for i in picked),
        "small_channel_available": sum(small(v) for v in videos),
        "small_max_subscribers": small_max,
        "rule": f"up to {quota} slots reserved for channels under {small_max:,} public subscribers, rest in API order",
    }


def scout(client, limit=12, offset=0, days=90, questions=None, crossref=None, extra=6, small_max=10_000,
          today=None):
    if not 1 <= limit <= 24 or not 0 <= offset < len(concepts()) or not 1 <= days <= 365 or not 0 <= extra <= 24:
        raise ValueError("Invalid scout limits")
    if not 100 <= small_max <= 10_000_000:
        raise ValueError("Invalid small-channel threshold")
    selected = concepts()[offset : offset + limit]
    questions = questions or Questions()
    crossref = crossref or Crossref()
    day = (today or datetime.now(timezone.utc).date()).toordinal()
    rows = []
    halted = False
    for i, c in enumerate(selected):
        row = {"concept": c, "youtube": [], "external": {}, "errors": {}}
        for q, order, duration in plan_searches(c, day + offset + i):
            entry = {"query": q, "order": order, "duration": duration}
            if halted or client.used >= client.budget:
                entry["status"] = "not attempted"
                row["youtube"].append(entry)
                continue
            try:
                r = client.search(q, days=days, pages=1, order=order, duration=duration)
                entry.update(status="ok", as_of=r["as_of"], more_results=r["more_results"], videos=[], channels={})
                # Limited raw records, no calculated performance metrics. Keep only a small review sample.
                sample, entry["sample"] = pick_sample(r["videos"], r["channels"], small_max=small_max)
                for v in sample:
                    snippet = v.get("snippet", {})
                    entry["videos"].append(
                        {
                            "id": v.get("id"),
                            "snippet": {
                                k: snippet[k]
                                for k in ("title", "channelId", "channelTitle", "publishedAt")
                                if k in snippet
                            },
                            "statistics": v.get("statistics", {}),
                            "contentDetails": {"duration": v.get("contentDetails", {}).get("duration")},
                            # Compact facts (title wording, captions, chapters, topics...) instead of raw text.
                            "features": features(v),
                        }
                    )
                ids = {v["snippet"].get("channelId") for v in entry["videos"]}
                for cid in ids:
                    if cid in r["channels"]:
                        ch = r["channels"][cid]
                        entry["channels"][cid] = {
                            "snippet": {
                                k: ch.get("snippet", {})[k]
                                for k in ("title", "publishedAt", "country")
                                if k in ch.get("snippet", {})
                            },
                            "statistics": ch.get("statistics", {}),
                        }
            except SourceError as e:
                entry.update(status="error", error=str(e))
                if str(e).split(" (", 1)[0] in ("HTTP 400", "HTTP 401", "HTTP 403", "HTTP 429"):
                    halted = True
            row["youtube"].append(entry)
        if i < extra:
            for name, fn in (
                ("questions", lambda: questions.collect(c["stack_site"], c["research_query"])),
                ("crossref", lambda: crossref.collect(c["research_query"])),
            ):
                try:
                    row["external"][name] = fn()
                except SourceError as e:
                    row["errors"][name] = str(e)
        rows.append(row)
    return {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "search_pages_attempted": client.used,
        "concepts": rows,
        "small_max_subscribers": small_max,
        "note": "YouTube records are individual, unchanged public metadata and limited to 12 per query for review, with up to half reserved for small channels. Long-video searches are sorted by views, so they show hits, not typical results. Search results are biased; other sources are independent research leads, not YouTube metrics. No ranking or inferred market size.",
    }


def write_scout(report, path):
    e = esc
    blocks = []
    for r in report["concepts"]:
        c = r["concept"]
        b = (
            "<h2>"
            + e(c["name"])
            + "</h2><p>"
            + e(c["premise"])
            + "</p><p><b>Pilot:</b> "
            + e(c["pilot"])
            + "<br><b>Tools:</b> "
            + e(c["tools"])
            + "</p>"
        )
        for q in r["youtube"]:
            status_cls = "ok" if q["status"] == "ok" else "warn"
            b += (
                "<h3>"
                + e(q["query"])
                + ' <span class="muted">('
                + e(q["order"] + (f", {q['duration']} videos" if q.get("duration") else ""))
                + ')</span> <span class="badge '
                + status_cls
                + '">'
                + e(q["status"])
                + "</span></h3>"
            )
            if q.get("error"):
                b += '<p class="muted">' + e(q["error"]) + "</p>"
            if q["status"] != "ok":
                continue
            smp = q.get("sample") or {}
            b += (
                '<p class="muted">Observed '
                + e(q["as_of"])
                + "; limited review sample, not all matches. "
                + e(
                    f"Kept {smp.get('kept')} of {smp.get('returned')} returned; "
                    f"{smp.get('small_channel_kept')} from small channels ({smp.get('rule')})."
                    if smp
                    else ""
                )
                + '</p><div class="table-wrap"><table><thead><tr><th>Video</th><th>Published</th><th>Views</th><th>Channel subscribers (public)</th><th>Duration</th></tr></thead><tbody>'
            )
            for v in q["videos"]:
                sn = v["snippet"]
                subs = subscribers(q["channels"].get(sn.get("channelId")))
                is_small = subs is not None and subs < report.get("small_max_subscribers", 10_000)
                b += (
                    '<tr><td><a href="https://www.youtube.com/watch?v='
                    + e(v["id"])
                    + '" rel="noreferrer">'
                    + e(sn.get("title"))
                    + '</a><br><span class="muted">'
                    + e(sn.get("channelTitle"))
                    + ("</span> <span class=\"badge ok\">small channel" if is_small else "")
                    + "</span></td><td>"
                    + e((sn.get("publishedAt") or "")[:10] or None)
                    + '</td><td class="num">'
                    + e(_fmt(v["statistics"].get("viewCount")))
                    + '</td><td class="num">'
                    + e(_fmt(subs))
                    + "</td><td>"
                    + e(_duration(v["contentDetails"].get("duration")))
                    + "</td></tr>"
                )
            b += "</tbody></table></div>"
        if r["external"] or r["errors"]:
            b += (
                "<details><summary>Independent question and paper leads</summary><pre>"
                + e(json.dumps(r["external"], indent=2))
                + "</pre>"
                + ("<p>" + e(r["errors"]) + "</p>" if r["errors"] else "")
                + "</details>"
            )
        blocks.append(b)
    body = (
        '<h1>Concept scout</h1><p class="muted">'
        + e(report["note"])
        + '</p><p class="muted">Generated '
        + e(report["as_of"])
        + "</p>"
        + "".join(blocks)
    )
    path.write_text(page("Concept scout", body), encoding="utf-8")


def _fmt(value):
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return value


def _duration(iso):
    """ISO 8601 duration (PT1H2M3S) to h:mm:ss; anything else is returned unchanged."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not iso or not m:
        return iso
    d, h, mi, s = (int(x or 0) for x in m.groups())
    h += 24 * d
    return f"{h}:{mi:02d}:{s:02d}" if h else f"{mi}:{s:02d}"


def diagnostics(report):
    rows = report["concepts"]
    qs = [q for r in rows for q in r["youtube"]]
    return {
        "concepts": len(rows),
        "search_pages_attempted": report["search_pages_attempted"],
        "successful_queries": sum(q["status"] == "ok" for q in qs),
        "planned_queries": len(qs),
        "external_checks": {k: sum(k in r["external"] for r in rows) for k in ("questions", "crossref")},
        "small_channel_videos_kept": sum((q.get("sample") or {}).get("small_channel_kept", 0) for q in qs),
        "errors": [{"query": q["query"], "error": q.get("error", q["status"])} for q in qs if q["status"] != "ok"],
        "external_errors": [{"concept": r["concept"]["id"], "errors": r["errors"]} for r in rows if r["errors"]],
    }
