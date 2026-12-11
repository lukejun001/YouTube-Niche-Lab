import csv, math
FIELDS=("ai_advantage","quality_gap","entry_ease","creative_headroom","production_economics","audience_demand")
WEIGHTS=(.22,.22,.15,.16,.10,.15)
def load_reviews(path):
    if not path: return {}
    result={}
    with open(path,encoding="utf-8-sig",newline="") as f:
        for r in csv.DictReader(f):
            key=r.get("id","").strip()
            if not key or key in result or not r.get("evidence","").strip(): raise ValueError("Unique id and evidence required")
            row={"evidence":r["evidence"]}
            for field in FIELDS:
                if (r.get(field) or "").strip():
                    v=float(r[field])
                    if not math.isfinite(v) or not 0<=v<=5: raise ValueError("Invalid score: "+field)
                    row[field]=v
            result[key]=row
    return result

def score(review=None):
    review=review or {}
    complete=bool(review.get("evidence","").strip()) and all(k in review for k in FIELDS)
    return {"opportunity_score":round(sum(w*review[k]*20 for k,w in zip(FIELDS,WEIGHTS)),1) if complete else None,"status":"reviewed hypothesis" if complete else "insufficient evidence","review_evidence":review.get("evidence")}
