"""Evidence-backed review scores. No score without evidence for every dimension."""

import csv
import math

FIELDS = (
    "ai_advantage", "quality_gap", "entry_ease", "creative_headroom", "production_economics", "audience_demand",
    "automation_fit", "policy_safety",
)
WEIGHTS = (0.18, 0.18, 0.13, 0.12, 0.07, 0.14, 0.10, 0.08)


def load_reviews(path):
    if not path:
        return {}
    result = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            key = (r.get("id") or "").strip()
            if not key or key in result or not (r.get("evidence") or "").strip():
                raise ValueError("Unique id and evidence required")
            row = {"evidence": r["evidence"]}
            for field in FIELDS:
                if (r.get(field) or "").strip():
                    v = float(r[field])
                    if not math.isfinite(v) or not 0 <= v <= 5:
                        raise ValueError("Invalid score: " + field)
                    row[field] = v
            result[key] = row
    return result


def score(review=None):
    review = review or {}
    has_evidence = bool(review.get("evidence", "").strip())
    reviewed = sum(k in review for k in FIELDS) if has_evidence else 0
    complete = has_evidence and reviewed == len(FIELDS)
    if complete:
        status = "reviewed hypothesis"
    elif reviewed:
        status = f"partial review ({reviewed}/{len(FIELDS)} dimensions)"
    else:
        status = "insufficient evidence"
    return {
        "opportunity_score": round(sum(w * review[k] * 20 for k, w in zip(FIELDS, WEIGHTS)), 1) if complete else None,
        "dimensions_reviewed": reviewed,
        "dimension_scores": {k: review[k] for k in FIELDS if k in review} if has_evidence else {},
        "status": status,
        "review_evidence": review.get("evidence"),
    }
