"""Run a diverse, bounded research sample; no derived YouTube market scores."""

from datetime import datetime, timezone
from pathlib import Path
import json, re
from .html_report import esc, page
from .concepts import concepts
from .independent import Questions, Crossref
from .sources import SourceError


def scout(client, limit=12, offset=0, days=90, questions=None, crossref=None, extra=6):
    if not 1 <= limit <= 24 or not 0 <= offset < 24 or not 1 <= days <= 365 or not 0 <= extra <= 24:
        raise ValueError("Invalid scout limits")
    selected = concepts()[offset : offset + limit]
    questions = questions or Questions()
    crossref = crossref or Crossref()
    rows = []
    halted = False
    for i, c in enumerate(selected):
        row = {"concept": c, "youtube": [], "external": {}, "errors": {}}
        for key, order in (("query_a", "relevance"), ("query_b", "date")):
            q = c[key]
            entry = {"query": q, "order": order}
            if halted or client.used >= client.budget:
                entry["status"] = "not attempted"
                row["youtube"].append(entry)
                continue
            try:
                r = client.search(q, days=days, pages=1, order=order)
                entry.update(status="ok", as_of=r["as_of"], more_results=r["more_results"], videos=[], channels={})
                # Limited raw records, no calculated performance metrics. Keep only a small review sample.
                for v in r["videos"][:12]:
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
                        }
                    )
                ids = {v["snippet"].get("channelId") for v in entry["videos"]}
                for cid in ids:
                    if cid in r["channels"]:
                        ch = r["channels"][cid]
                        entry["channels"][cid] = {
                            "snippet": {
                                k: ch.get("snippet", {})[k]
                                for k in ("title", "publishedAt")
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
        "note": "YouTube records are individual, unchanged public metadata and limited to 12 per query for review. Search results are biased; other sources are independent research leads, not YouTube metrics. No ranking or inferred market size.",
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
                + e(q["order"])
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
            b += (
                '<p class="muted">Observed '
                + e(q["as_of"])
                + '; limited review sample, not all matches.</p><div class="table-wrap"><table><thead><tr><th>Video</th><th>Published</th><th>Views</th><th>Channel subscribers (public)</th><th>Duration</th></tr></thead><tbody>'
            )
            for v in q["videos"]:
                sn = v["snippet"]
                ch = q["channels"].get(sn.get("channelId"), {}).get("statistics", {})
                subs = None if ch.get("hiddenSubscriberCount") else ch.get("subscriberCount")
                b += (
                    '<tr><td><a href="https://www.youtube.com/watch?v='
                    + e(v["id"])
                    + '" rel="noreferrer">'
                    + e(sn.get("title"))
                    + '</a><br><span class="muted">'
                    + e(sn.get("channelTitle"))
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
        "errors": [{"query": q["query"], "error": q.get("error", q["status"])} for q in qs if q["status"] != "ok"],
        "external_errors": [{"concept": r["concept"]["id"], "errors": r["errors"]} for r in rows if r["errors"]],
    }
