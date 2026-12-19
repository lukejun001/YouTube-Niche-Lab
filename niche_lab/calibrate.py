"""Compare review scores with how your OWN pilot videos performed (YouTube Studio export).

Only owned-channel analytics are used: export from YouTube Studio > Analytics > Advanced mode > Export
(Comma-separated values), and use "Table data.csv". A pilots CSV maps each pilot video to the hypothesis
it tested (columns: video_id, hypothesis_id). With a handful of pilots this is a sanity check, not a fit:
weights are never changed automatically.
"""

import csv
import json
import re
from pathlib import Path

from .rank import FIELDS, load_reviews, score

# Normalized header fragment -> metric name. Studio column names vary by export and language settings.
METRICS = {
    "views": "views",
    "watch time (hours)": "watch_hours",
    "average view duration": "avg_view_seconds",
    "average percentage viewed": "avg_percent_viewed",
    "impressions click-through rate": "ctr_percent",
    "impressions": "impressions",
    "subscribers": "subscribers_gained",
}
ID_COLUMNS = ("content", "video", "video id")


def _norm(header):
    return re.sub(r"\s+", " ", (header or "").strip().lower().replace("(%)", "").strip())


def _number(value):
    value = (value or "").strip().replace(",", "").rstrip("%")
    if re.fullmatch(r"\d+(:\d{1,2}){1,2}", value):  # h:mm:ss or m:ss
        secs = 0
        for part in value.split(":"):
            secs = secs * 60 + int(part)
        return float(secs)
    try:
        return float(value)
    except ValueError:
        return None


def load_analytics(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = {h: _norm(h) for h in reader.fieldnames or []}
        id_col = next((h for h, n in headers.items() if n in ID_COLUMNS), None)
        if not id_col:
            raise ValueError("No 'Content' (video ID) column: export from Studio Analytics > Advanced mode")
        cols = {}
        for h, n in headers.items():
            for fragment, metric in METRICS.items():  # longer fragments first, so "impressions ctr" wins
                if n.startswith(fragment) and metric not in cols.values():
                    cols[h] = metric
                    break
        rows = {}
        for r in reader:
            vid = (r.get(id_col) or "").strip()
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                rows[vid] = {m: _number(r.get(h)) for h, m in cols.items()}
        return rows


def load_pilots(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        pilots = [(r.get("video_id", "").strip(), r.get("hypothesis_id", "").strip()) for r in csv.DictReader(f)]
    if not pilots or any(not v or not h for v, h in pilots):
        raise ValueError("Pilots CSV needs video_id and hypothesis_id on every row")
    return pilots


def _ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None, len(pairs)
    rx, ry = _ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs])
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    var = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return (round(cov / var, 3) if var else None), len(pairs)


def calibrate(analytics_path, pilots_path, reviews_path):
    analytics = load_analytics(analytics_path)
    pilots = load_pilots(pilots_path)
    reviews = load_reviews(reviews_path)
    rows = []
    for video, hyp in pilots:
        s = score(reviews.get(hyp))
        rows.append(
            {
                "video_id": video,
                "hypothesis_id": hyp,
                "opportunity_score": s["opportunity_score"],
                "dimension_scores": s["dimension_scores"],
                "metrics": analytics.get(video),
            }
        )
    metrics = sorted({m for r in rows if r["metrics"] for m in r["metrics"]})
    predictors = ["opportunity_score", *FIELDS]
    table = {}
    for p in predictors:
        xs = [r["opportunity_score"] if p == "opportunity_score" else r["dimension_scores"].get(p) for r in rows]
        table[p] = {}
        for m in metrics:
            ys = [(r["metrics"] or {}).get(m) for r in rows]
            rho, n = spearman(xs, ys)
            table[p][m] = {"spearman": rho, "n": n}
    n = len(rows)
    return {
        "pilots": rows,
        "missing_analytics": [r["video_id"] for r in rows if not r["metrics"]],
        "unreviewed": [r["hypothesis_id"] for r in rows if r["opportunity_score"] is None],
        "rank_correlation": table,
        "caution": (
            f"{n} pilots. Under ~10 pilots these correlations are anecdotes, not evidence; views also depend on "
            "video age, topic luck and thumbnails. Use them to question the review, not to retune weights."
        ),
    }


def render(result):
    lines = [result["caution"]]
    if result["missing_analytics"]:
        lines.append("No analytics row for: " + ", ".join(result["missing_analytics"]))
    if result["unreviewed"]:
        lines.append("Not fully reviewed (no opportunity score): " + ", ".join(result["unreviewed"]))
    for p, by_metric in result["rank_correlation"].items():
        cells = [f"{m} {v['spearman']:+.2f} (n={v['n']})" for m, v in by_metric.items() if v["spearman"] is not None]
        if cells:
            lines.append(f"{p}: " + ", ".join(cells))
    return "\n".join(lines)


def write(result, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
