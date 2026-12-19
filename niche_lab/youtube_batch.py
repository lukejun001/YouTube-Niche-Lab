"""Quota-bounded API discovery. Reports operational coverage, not market metrics."""

from .sources import YouTube, SourceError
from .catalog import seed_catalog


def run_batch(client, subjects, days=30):
    catalog = seed_catalog()
    if not subjects or any(s not in {n.subject for n in catalog} for s in subjects):
        raise ValueError("Unknown or empty subject selection")
    plan = []
    for subject in dict.fromkeys(subjects):
        n = next(n for n in catalog if n.subject == subject)
        # Two search phrases and two ordering modes reduce (not eliminate) search bias.
        plan.extend([(subject, n.query, "date"), (subject, n.alternatives[0], "relevance")])
    results = []
    for subject, q, order in plan:
        if client.used >= client.budget:
            results.append({"subject": subject, "query": q, "order": order, "status": "not attempted: budget"})
            continue
        try:
            r = client.search(q, days=days, pages=1, order=order)
            # Counts are operational response diagnostics, not estimates of market size.
            results.append(
                {
                    "subject": subject,
                    "query": q,
                    "order": order,
                    "status": "ok",
                    "search_pages": r["search_pages_used"],
                    "video_records_returned": len(r["videos"]),
                    "channel_records_returned": len(r["channels"]),
                    "more_results": r["more_results"],
                }
            )
        except SourceError as e:
            results.append({"subject": subject, "query": q, "order": order, "status": "error", "error": str(e)})
            # Auth/permission/quota failures should stop requests for this run.
            if str(e).split(" (", 1)[0] in ("HTTP 400", "HTTP 401", "HTTP 403", "HTTP 429"):
                break
    return {
        "planned": len(plan),
        "search_pages_attempted": client.used,
        "successful_queries": sum(r["status"] == "ok" for r in results),
        "results": results,
        "scope": "operational retrieval diagnostics; not an estimate of competition or demand",
    }
