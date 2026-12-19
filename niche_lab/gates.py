"""Three gates between "an idea" and "a niche with a high likelihood of success", with targets set in advance.

  Stage 1  desk evidence    weeks of scouting, newcomer channels breaking out, advocate AND sceptic reviews
                            clearing minimum scores (demand, entry, AI advantage, automation fit, policy safety)
  Stage 2  competitor study enough analyzed competitor videos with notes (incl. a small channel), then a review
                            written after that evidence confirming a quality gap and episode headroom
  Stage 3  pilots           your own published pilots, predictions recorded BEFORE publishing, and their
                            YouTube Studio numbers beating your targets

Only a niche through stage 3 earns "high likelihood". Targets live in state/goal.json; the defaults are starting
guesses to replace after your first pilots. Gate results are the lab's own conclusions: each run appends them to
state/findings/gates-history.jsonl (kept), so you can see a niche improve or fade over weeks.
"""

import csv
import json
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import chat_review
from .calibrate import load_analytics
from .concepts import concepts
from .rank import FIELDS, load_reviews
from .snapshots import _parse, coverage, newcomer_breakouts, observations

GOAL_FILE = Path("state/goal.json")
LABELS = Path("state/breakout-labels.json")
PILOTS = Path("state/pilots")
GOAL_DEFAULTS = {
    "success": "Reach YouTube's monetisation threshold (1,000 subscribers and 4,000 public watch hours) within "
               "12 months of the first upload, with at most 3 hours of human work per video.",
    "newcomer_max_subscribers": 10_000,
    "newcomer_max_channel_age_days": 365,
    "breakout_views": 20_000,
    "stage1_min_evidence_days": 7,
    "stage1_min_snapshots": 3,
    "stage1_min_newcomer_channels": 2,
    "stage1_min_scores": {"audience_demand": 3, "entry_ease": 3, "ai_advantage": 3, "automation_fit": 3, "policy_safety": 3},
    "stage2_min_analyzed": 4,
    "stage2_min_small_analyzed": 1,
    "stage2_min_scores": {"quality_gap": 3, "creative_headroom": 3},
    "stage3_min_pilots": 5,
    "stage3_min_days": 28,
    "stage3_median_ctr_percent": 4.0,
    "stage3_median_avg_percent_viewed": 35.0,
    "stage3_median_views": 300,
    "note": "Starting guesses, not facts. Replace them with your own once your first pilots report.",
}


def load_goal(path=None):
    path = Path(path or GOAL_FILE)
    saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    goal = {**GOAL_DEFAULTS, **{k: v for k, v in saved.items() if k in GOAL_DEFAULTS}}
    for k in ("stage1_min_scores", "stage2_min_scores"):
        goal[k] = {**GOAL_DEFAULTS[k], **(saved.get(k) or {})}
    return goal


def save_goal(changes, path=None):
    path = Path(path or GOAL_FILE)
    unknown = set(changes) - set(GOAL_DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown goal fields {sorted(unknown)}; known: {sorted(GOAL_DEFAULTS)}")
    for k in ("stage1_min_scores", "stage2_min_scores"):
        if k in changes and (set(changes[k]) - set(FIELDS) or not all(0 <= float(v) <= 5 for v in changes[k].values())):
            raise ValueError(f"{k} maps rubric dimensions {FIELDS} to 0-5")
    current = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    current.update(changes)
    current["changed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
    return load_goal(path)


# ---------- breakout relevance (a chat's judgment; kept) ----------

def load_labels(path=None):
    path = Path(path or LABELS)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def label_breakouts(hypothesis_id, relevant=(), irrelevant=(), path=None):
    """Record which newcomer breakouts are really about this niche. Search results include off-topic videos,
    so stage 1 counts only breakouts a person or chatbot confirmed."""
    path = Path(path or LABELS)
    labels = load_labels(path)
    mine = labels.setdefault(hypothesis_id, {})
    for vid in relevant:
        mine[vid] = True
    for vid in irrelevant:
        mine[vid] = False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(labels, indent=2), encoding="utf-8")
    return {"relevant": sum(v for v in mine.values()), "irrelevant": sum(not v for v in mine.values())}


# ---------- pilots and predictions (your own channel's data; kept) ----------

def add_pilot(video_id, hypothesis_id, published, folder=None):
    folder = Path(folder or PILOTS)
    datetime.strptime(published, "%Y-%m-%d")
    if len(video_id) != 11:
        raise ValueError("video_id is the 11-character YouTube id of YOUR published pilot")
    path = folder / "pilots.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8"))) if path.is_file() else []
    rows = [r for r in rows if r["video_id"] != video_id] + [
        {"video_id": video_id, "hypothesis_id": hypothesis_id, "published": published}]
    folder.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["video_id", "hypothesis_id", "published"])
        w.writeheader()
        w.writerows(rows)
    return rows


def pilots(folder=None):
    path = Path(folder or PILOTS) / "pilots.csv"
    return list(csv.DictReader(path.open(encoding="utf-8"))) if path.is_file() else []


def record_prediction(hypothesis_id, label, views_28d, ctr_percent, avg_percent_viewed, reasoning="", folder=None):
    """A forecast for one pilot, written before it is published. `label` names the pilot (title or video id)."""
    folder = Path(folder or PILOTS)
    for name, v, hi in (("views_28d", views_28d, 10**9), ("ctr_percent", ctr_percent, 100),
                        ("avg_percent_viewed", avg_percent_viewed, 100)):
        if not 0 <= float(v) <= hi:
            raise ValueError(f"{name} out of range")
    row = {"hypothesis_id": hypothesis_id, "label": label, "views_28d": views_28d, "ctr_percent": ctr_percent,
           "avg_percent_viewed": avg_percent_viewed, "reasoning": reasoning[:500],
           "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "predictions.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def predictions(folder=None):
    path = Path(folder or PILOTS) / "predictions.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.is_file() else []


def latest_analytics(folder=None):
    exports = sorted((Path(folder or PILOTS) / "analytics").glob("*.csv"), key=lambda p: p.stat().st_mtime)
    return (load_analytics(exports[-1]), exports[-1].name) if exports else ({}, None)


# ---------- evaluation ----------

def _reviews(output):
    output = Path(output)
    merged = chat_review.merge(output)
    for path in (merged, output / "reviews.csv"):
        if path and Path(path).is_file():
            return load_reviews(path)
    return {}


def _analyses(ephemeral, concept_id, small_max):
    out = []
    for f in (Path(ephemeral) / "analysis").glob("*.json") if (Path(ephemeral) / "analysis").is_dir() else []:
        try:
            a = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        ctx = a.get("context") or {}
        if ctx.get("concept_id") != concept_id or not (a.get("ai_notes") or {}).get("notes"):
            continue
        subs = ctx.get("channel_subscribers")
        small = ctx.get("small_channel") if "small_channel" in ctx else (subs is not None and subs < small_max)
        out.append({"video": a.get("video"), "analyzed_at": a.get("analyzed_at"), "small": bool(small),
                    "quality": (a["ai_notes"]["notes"] or {}).get("quality")})
    return out


def _check(name, ok, detail):
    return {"check": name, "ok": bool(ok), "detail": detail}


def evaluate(ephemeral="ephemeral", output="output", goal=None, pilots_folder=None, log_path=None, now=None,
             labels_path=None):
    """Gate results for every concept hypothesis, most advanced first."""
    goal = goal or load_goal()
    now = now or datetime.now(timezone.utc)
    seen = observations(ephemeral)
    cov = coverage(ephemeral)
    first, last = _parse_stamp(cov["first"]), _parse_stamp(cov["last"])
    span_days = (last - first).days if first and last else 0
    reviews = _reviews(output)
    log = chat_review.history(log_path)
    plist = pilots(pilots_folder)
    preds = predictions(pilots_folder)
    analytics, export = latest_analytics(pilots_folder)
    labels = load_labels(labels_path or (Path(pilots_folder).parent / "breakout-labels.json" if pilots_folder else None))
    results = []
    for c in concepts():
        hid = "concept-" + c["id"]
        review = reviews.get(hid, {})
        roles = {e["role"] for e in log if e["id"] == hid}
        breakouts = newcomer_breakouts(seen, c["id"], goal["newcomer_max_subscribers"],
                                       goal["newcomer_max_channel_age_days"], goal["breakout_views"])
        mine = labels.get(hid, {})
        for b in breakouts:
            b["confirmed"] = mine.get(b["video"])
        channels = {b["channel_id"] for b in breakouts if b["confirmed"] is True}
        unchecked = sum(b["confirmed"] is None for b in breakouts)

        def scores_ok(mins):
            low = [f"{k} {review.get(k, 'unscored')}" for k, v in mins.items()
                   if not isinstance(review.get(k), (int, float)) or review[k] < v]
            return not low, ("all at or above target" if not low else "below target or unscored: " + ", ".join(low))

        s1_ok, s1_detail = scores_ok(goal["stage1_min_scores"])
        stage1 = [
            _check("evidence gathered over time", cov["snapshots"] >= goal["stage1_min_snapshots"]
                   and span_days >= goal["stage1_min_evidence_days"],
                   f"{cov['snapshots']} snapshots over {span_days} days (need {goal['stage1_min_snapshots']} over "
                   f"{goal['stage1_min_evidence_days']}+)"),
            _check("newcomer channels breaking out", len(channels) >= goal["stage1_min_newcomer_channels"],
                   f"{len(channels)} confirmed on-topic newcomer channels with a video past {goal['breakout_views']:,} "
                   f"views in 90 days (need {goal['stage1_min_newcomer_channels']}); {unchecked} breakouts not yet "
                   "checked for relevance (chat task check_breakouts)"),
            _check("advocate and sceptic reviews", {"advocate", "sceptic"} <= roles,
                   "both done" if {"advocate", "sceptic"} <= roles else "missing: " + ", ".join(sorted({"advocate", "sceptic"} - roles))),
            _check("stage 1 scores (lower of the two reviews)", s1_ok, s1_detail),
        ]
        studied = _analyses(ephemeral, c["id"], goal["newcomer_max_subscribers"])
        latest = max((a["analyzed_at"] for a in studied), default=None)
        after = [e for e in log if e["id"] == hid and latest and e["saved_at"] >= latest[:19]]
        s2_ok, s2_detail = scores_ok(goal["stage2_min_scores"])
        stage2 = [
            _check("competitor videos studied", len(studied) >= goal["stage2_min_analyzed"]
                   and sum(a["small"] for a in studied) >= goal["stage2_min_small_analyzed"],
                   f"{len(studied)} analyzed with notes, {sum(a['small'] for a in studied)} from small channels "
                   f"(need {goal['stage2_min_analyzed']}, {goal['stage2_min_small_analyzed']} small)"),
            _check("reviewed after studying them", bool(after), "yes" if after else "no review saved since the latest analysis"),
            _check("quality gap and headroom confirmed", s2_ok, s2_detail),
        ]
        mine = [p for p in plist if p["hypothesis_id"] == hid]
        old = [p for p in mine if (now.date() - datetime.strptime(p["published"], "%Y-%m-%d").date()).days >= goal["stage3_min_days"]]
        # Each pilot needs its own forecast, made on or before its publish date.
        avail = sorted(x["made_at"][:10] for x in preds if x["hypothesis_id"] == hid)
        predicted = []
        for p in sorted(mine, key=lambda p: p["published"]):
            i = next((i for i, d in enumerate(avail) if d <= p["published"]), None)
            if i is not None:
                avail.pop(i)
                predicted.append(p)
        metrics = [analytics[p["video_id"]] for p in old if p["video_id"] in analytics]

        def med(key):
            vals = [m[key] for m in metrics if m.get(key) is not None]
            return statistics.median(vals) if vals else None
        ctr, apv, views = med("ctr_percent"), med("avg_percent_viewed"), med("views")
        stage3 = [
            _check("pilots old enough", len(old) >= goal["stage3_min_pilots"],
                   f"{len(old)} pilots published {goal['stage3_min_days']}+ days ago (need {goal['stage3_min_pilots']}); {len(mine)} in total"),
            _check("predictions made before publishing", mine and len(predicted) == len(mine),
                   f"{len(predicted)} of {len(mine)} pilots have a forecast from before they were published"),
            _check("pilot results beat targets", metrics and all(v is not None and v >= t for v, t in (
                (ctr, goal["stage3_median_ctr_percent"]), (apv, goal["stage3_median_avg_percent_viewed"]),
                (views, goal["stage3_median_views"]))),
                   f"median CTR {ctr}% (target {goal['stage3_median_ctr_percent']}), avg viewed {apv}% "
                   f"(target {goal['stage3_median_avg_percent_viewed']}), views {views} (target {goal['stage3_median_views']})"
                   + (f"; Studio export {export}" if export else "; no Studio export imported")),
        ]
        stages = [stage1, stage2, stage3]
        reached = 0
        for s in stages:
            if all(x["ok"] for x in s):
                reached += 1
            else:
                break
        nxt = next((x for s in stages for x in s if not x["ok"]), None)
        results.append({
            "id": hid, "concept": c["id"], "name": c["name"], "origin": c.get("origin", "curated"),
            "stage_passed": reached, "verdict": VERDICTS[reached],
            "next": f"{nxt['check']}: {nxt['detail']}" if nxt else "keep publishing and re-check monthly",
            "stage1": stage1, "stage2": stage2, "stage3": stage3,
            "newcomer_breakouts": [b for b in breakouts if b["confirmed"] is not False][:8], "reviews": sorted(roles),
            "score_used": {k: review.get(k) for k in FIELDS},
        })
    results.sort(key=lambda r: (r["stage_passed"], sum(x["ok"] for s in ("stage1", "stage2", "stage3") for x in r[s]),
                                sum(b.get("confirmed") is True for b in r["newcomer_breakouts"]),
                                len(r["newcomer_breakouts"])), reverse=True)
    return {"as_of": now.isoformat(timespec="seconds"), "goal": goal, "evidence": cov | {"span_days": span_days},
            "niches": results}


VERDICTS = {
    0: "Not yet supported: stage 1 desk evidence incomplete.",
    1: "Promising on desk evidence; study competitors next.",
    2: "Strong candidate; run pilots to test it.",
    3: "High likelihood: your own pilots beat the targets you set in advance.",
}


def _parse_stamp(name):
    try:
        return datetime.strptime(name, "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc) if name else None
    except ValueError:
        return None


def write(result, output="output", history="state/findings/gates-history.jsonl"):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    (output / "gates.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [f"# Niche gates ({result['as_of'][:10]})", "", f"Goal: {result['goal']['success']}", "",
             f"Evidence: {result['evidence']['snapshots']} snapshots over {result['evidence']['span_days']} days, "
             f"{result['evidence']['videos_seen']} videos and {result['evidence']['channels_seen']} channels seen.", "",
             "| Niche | Stages passed | Verdict | Next step |", "|---|---|---|---|"]
    for r in result["niches"]:
        lines.append(f"| {r['name']} | {r['stage_passed']}/3 | {r['verdict']} | {r['next']} |")
    (output / "gates.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    hist = Path(history)
    hist.parent.mkdir(parents=True, exist_ok=True)
    with hist.open("a", encoding="utf-8") as f:
        for r in result["niches"]:  # our own conclusions only, no YouTube records
            f.write(json.dumps({"date": result["as_of"][:10], "id": r["id"], "stage_passed": r["stage_passed"],
                                "failing": [x["check"] for s in ("stage1", "stage2", "stage3") for x in r[s] if not x["ok"]]}) + "\n")
    return output / "gates.md"


def trend(hypothesis_id, history="state/findings/gates-history.jsonl"):
    path = Path(history)
    if not path.is_file():
        return []
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in rows if r["id"] == hypothesis_id]
