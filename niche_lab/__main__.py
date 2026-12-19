"""Command-line entry point: python -m niche_lab <command> --help"""

import argparse
import csv
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from .catalog import seed_catalog, SUBJECTS
from .concepts import concepts
from .env import load_env
from .html_report import write_report
from .rank import score, load_reviews, FIELDS
from .scout import scout, write_scout, diagnostics
from .screen import subject_screen, review_packet
from .sources import Wikimedia, HackerNews, YouTube, SourceError
from .youtube_batch import run_batch


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def youtube_key():
    return os.getenv("YOUTUBE_API_KEY") or os.getenv("YOUTUBE_KEY")


def build_parser():
    p = argparse.ArgumentParser(
        prog="python -m niche_lab", description="Research-first niche discovery for original AI-assisted videos."
    )
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="Write the 240 subject x format hypotheses to JSON")
    g.add_argument("--out", default="output/catalog.json")

    r = sub.add_parser("research", help="Collect keyless subject evidence and build the HTML/JSON report")
    r.add_argument("--out", default="output")
    r.add_argument("--subjects", type=int, default=8, help="How many subjects to research (default 8)")
    r.add_argument("--subject", action="append", default=[], help="Pick a subject by name (repeatable)")
    r.add_argument("--reviews", help="CSV of reviews (from review-template.csv or the review command)")
    r.add_argument("--hn", action="store_true", help="Also count Hacker News stories")

    sub.add_parser("subjects", help="List the subject names usable with --subject")

    y = sub.add_parser("youtube", help="Show raw recent YouTube search results for one query")
    y.add_argument("query")
    y.add_argument("--days", type=int, default=90)
    y.add_argument("--pages", type=int, default=1)
    y.add_argument("--budget", type=int, default=5)

    b = sub.add_parser("youtube-batch", help="Bounded YouTube discovery benchmark across subjects")
    b.add_argument("--subject", action="append", required=True)
    b.add_argument("--days", type=int, default=30)
    b.add_argument("--budget", type=int, default=8)

    sub.add_parser("concepts", help="List the 24 curated channel premises")

    s = sub.add_parser("scout", help="Bounded discovery pass over the curated concepts")
    s.add_argument("--limit", type=int, default=12)
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--budget", type=int, default=24)
    s.add_argument("--days", type=int, default=90)
    s.add_argument("--extra", type=int, default=6)
    s.add_argument("--out", default="ephemeral")

    v = sub.add_parser("review", help="Optional, paid: have Claude draft rubric reviews with cited web evidence")
    v.add_argument(
        "--packet", default="output/review-packet.json", help="review-packet.json written by the research command"
    )
    v.add_argument("--out", default="output/claude-reviews.csv")
    v.add_argument(
        "--id", action="append", default=[], help="Hypothesis ID to review (repeatable); default: the first --limit"
    )
    v.add_argument("--limit", type=int, default=3, help="Most hypotheses to review this run (1-30, default 3)")
    v.add_argument("--searches", type=int, default=8, help="Most web searches per hypothesis (1-20, default 8)")
    v.add_argument("--model", default="claude-opus-5-5")
    v.add_argument("--effort", default="high", choices=("low", "medium", "high", "xhigh", "max"))
    return p


def cmd_research(a, p, catalog):
    if not 1 <= a.subjects <= len(SUBJECTS):
        p.error(f"--subjects must be 1-{len(SUBJECTS)}")
    unknown = set(a.subject) - {n.subject for n in catalog}
    if unknown:
        p.error("Unknown subject: " + ", ".join(sorted(unknown)) + " (see: python -m niche_lab subjects)")
    selected = list(dict.fromkeys(n.subject for n in catalog if not a.subject or n.subject in a.subject))[: a.subjects]
    try:
        reviews = load_reviews(a.reviews)
    except (OSError, ValueError) as exc:
        p.error(f"Could not read reviews: {exc}")
    if set(reviews) - {n.id for n in catalog}:
        p.error("Unknown review ID")

    evidence, failures = {}, {}
    sources = [("wikimedia", Wikimedia())] + ([("hn", HackerNews())] if a.hn else [])
    for subject in selected:
        n = next(n for n in catalog if n.subject == subject)
        evidence[subject] = {}
        for name, source in sources:
            try:
                evidence[subject][name] = source.collect(n.article if name == "wikimedia" else subject)
            except SourceError as exc:
                failures.setdefault(subject, {})[name] = str(exc)
    coverage = {
        name: {"attempted": len(selected), "successful": sum(name in v for v in evidence.values())}
        for name, _ in sources
    }

    rows = []
    for n in catalog:
        if n.subject not in selected:
            continue
        links = {
            "YouTube": "https://www.youtube.com/results?" + urlencode({"search_query": n.query}),
            "Trends": "https://trends.google.com/trends/explore?"
            + urlencode({"date": "today 3-m", "gprop": "youtube", "q": n.query}),
        }
        for i, q in enumerate(n.alternatives, 1):
            links[f"Alternative {i}"] = "https://www.youtube.com/results?" + urlencode({"search_query": q})
        rows.append({**asdict(n), **score(reviews.get(n.id)), "links": links})
    rows.sort(
        key=lambda r: (r["opportunity_score"] is not None, r["opportunity_score"] or 0, r["dimensions_reviewed"]),
        reverse=True,
    )

    report = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "coverage": coverage,
        "evidence": evidence,
        "errors": failures,
        "subject_screen": subject_screen(evidence),
        "niches": rows,
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "report.json", report)
    write_report(report, out / "report.html")
    write_json(out / "review-packet.json", review_packet(rows, evidence))
    with (out / "review-template.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", *FIELDS, "evidence"])
        w.writeheader()
        w.writerows({"id": r["id"]} for r in rows)
    print(json.dumps(coverage))
    print(
        f"{len(rows)} hypotheses; {sum(r['opportunity_score'] is not None for r in rows)} reviewed; report: {out / 'report.html'}"
    )
    return 0 if any(c["successful"] for c in coverage.values()) else 2


def main(argv=None):
    if argv is None:
        load_env()  # local .env only for real CLI runs, never inside tests
    p = build_parser()
    a = p.parse_args(argv)
    catalog = seed_catalog()

    if a.command == "concepts":
        print(json.dumps(concepts(), indent=2))
        return 0
    if a.command == "subjects":
        print("\n".join(s[0] for s in SUBJECTS))
        return 0
    if a.command == "generate":
        write_json(a.out, [asdict(n) for n in catalog])
        print(f"{len(catalog)} hypotheses")
        return 0
    if a.command == "research":
        return cmd_research(a, p, catalog)
    if a.command == "review":
        from .claude_review import run

        try:
            summary = run(a.packet, a.out, a.id, a.limit, a.model, a.effort, a.searches)
        except FileNotFoundError:
            print(f"No review packet at {a.packet}. Run: python -m niche_lab research", file=sys.stderr)
            return 2
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps(summary, indent=2))
        print(f"Next: python -m niche_lab research --reviews {a.out}")
        return 0 if summary["reviewed"] else 2

    # Commands below call the official YouTube Data API.
    try:
        if a.command == "scout":
            report = scout(YouTube(youtube_key(), budget=a.budget), a.limit, a.offset, a.days, extra=a.extra)
            out = Path(a.out)
            write_json(out / "scout.json", report)
            write_scout(report, out / "scout.html")
            d = diagnostics(report)
            print(json.dumps(d, indent=2))
            return 0 if d["successful_queries"] == d["planned_queries"] else 2
        if a.command == "youtube-batch":
            result = run_batch(YouTube(youtube_key(), budget=a.budget), a.subject, a.days)
            print(json.dumps(result, indent=2))
            return 0 if result["successful_queries"] == result["planned"] and result["successful_queries"] > 0 else 2
        if a.command == "youtube":
            result = YouTube(youtube_key(), budget=a.budget).search(a.query, a.days, a.pages)
            print(json.dumps(result, indent=2))  # ASCII-escaped: safe on any Windows console code page
            return 0
    except (SourceError, ValueError) as exc:
        hint = " (set it in .env or your shell; see .env.example)" if "YOUTUBE_API_KEY" in str(exc) else ""
        print(str(exc) + hint, file=sys.stderr)
        return 2
    p.error("Unknown command")


if __name__ == "__main__":
    raise SystemExit(main())
