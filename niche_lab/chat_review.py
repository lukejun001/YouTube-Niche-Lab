"""Niche reviews written by a chatbot in conversation (free with the chat app), in the CSV format the paid
API reviewer writes. Two roles per niche:

  advocate  the normal review: what the evidence supports
  sceptic   a separate pass that looks for reasons the niche fails (saturation, no newcomer breakouts,
            policy risk, weak automation fit), so the same mind does not both propose and approve

When both exist, the merged review used for ranking takes the LOWER score per dimension. Every save is also
appended to state/reviews-log.jsonl (our own judgments, kept permanently) so gates can tell whether a
review came after the evidence it should have used. Links are recorded as cited in chat, not machine-checked.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from .claude_review import EVIDENCE_REQUIRED, FIELDS, build_prompt, evidence_text, read_existing, validate
from .evidence import evidence_urls

ROLES = ("advocate", "sceptic")
LOG = Path("state/reviews-log.jsonl")

SCEPTIC = (
    "You are the SCEPTIC reviewer. Another reviewer may like this niche; your job is to find why it would fail "
    "for a new, largely automated channel. Look hardest for: established channels that already do it well; no small "
    "or new channels getting views recently; demand that exists on Wikipedia or forums but not on YouTube; episodes "
    "that would look templated or mass-produced under YouTube's inauthentic-content rules; reliance on a synthetic "
    "voice; production steps an automated pipeline cannot do well. Score low where the evidence is thin. "
)


def csv_path(out_dir, role):
    return Path(out_dir) / ("reviews.csv" if role == "advocate" else "reviews-sceptic.csv")


def _packet(packet_path):
    path = Path(packet_path)
    if not path.is_file():
        raise ValueError("No review packet yet: run the pipeline (its report stage writes one)")
    return json.loads(path.read_text(encoding="utf-8"))


def _hypothesis(packet, hypothesis_id):
    h = next((h for h in packet["hypotheses"] if h["id"] == hypothesis_id), None)
    if h is None:
        raise ValueError(f"Unknown hypothesis {hypothesis_id}")
    return h


def prompt(hypothesis_id, packet_path="output/review-packet.json", role="advocate", extra=None):
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    packet = _packet(packet_path)
    h = _hypothesis(packet, hypothesis_id)
    signals = {s["subject"]: s for s in packet.get("subjects", [])}
    text = build_prompt(h, signals.get(h["subject"], {})).rsplit("Research with web search", 1)[0]
    if extra:
        text += "<lab_findings>\n" + json.dumps(extra, indent=2, ensure_ascii=False) + "\n</lab_findings>\n\n"
    return (
        (SCEPTIC if role == "sceptic" else "")
        + text + "Research with whatever web tools you have (search YouTube and the web for current evidence). "
        "Rules: " + " ".join(packet.get("rules", [])) + " Scale: " + packet.get("scale", "0-5")
        + f". Then call save_niche_review with role \"{role}\" and a score (or null when unsupported), reasoning and "
        "source URLs for every dimension: " + ", ".join(FIELDS) + ". " + ", ".join(sorted(EVIDENCE_REQUIRED))
        + " need at least one source URL."
    )


def _write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", *FIELDS, "evidence"], extrasaction="ignore")
        w.writeheader()
        w.writerows(rows.values())


def save(hypothesis_id, dimensions, summary, uncertainties="", pilot_ideas=(), reviewer="a chatbot",
         packet_path="output/review-packet.json", out_csv=None, role="advocate", log_path=None):
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    packet = _packet(packet_path)
    h = _hypothesis(packet, hypothesis_id)
    if not isinstance(dimensions, dict) or set(dimensions) - set(FIELDS):
        raise ValueError(f"dimensions must be an object with keys from {FIELDS}")
    out_csv = Path(out_csv or csv_path(Path(packet_path).parent, role))
    cited = {s for d in dimensions.values() if isinstance(d, dict) for s in d.get("sources") or [] if isinstance(s, str)}
    allowed = cited | evidence_urls(h.get("collected"))
    dims = validate({"dimensions": dimensions}, allowed)
    for d in dims.values():
        if d["sources"]:
            d["note"] = (d["note"] + "; " if d["note"] else "") + "sources cited in chat, not machine-checked"
    rows = read_existing(out_csv)
    rows[hypothesis_id] = {
        "id": hypothesis_id,
        **{f: "" if dims[f]["score"] is None else f"{dims[f]['score']:g}" for f in FIELDS},
        "evidence": f"[{role}] " + evidence_text(reviewer, dims, summary, uncertainties)
        + (" | Pilot ideas: " + "; ".join(pilot_ideas) if pilot_ideas else ""),
    }
    _write_csv(out_csv, rows)
    scores = {f: dims[f]["score"] for f in FIELDS}
    log = Path(log_path or LOG)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"id": hypothesis_id, "role": role, "reviewer": reviewer,
                            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "scores": scores, "summary": summary[:500]}) + "\n")
    return scores


def merge(out_dir="output"):
    """Write reviews-merged.csv: the lower score per dimension where both roles reviewed. Returns its path or None."""
    advocate = read_existing(csv_path(out_dir, "advocate"))
    sceptic = read_existing(csv_path(out_dir, "sceptic"))
    if not advocate and not sceptic:
        return None
    rows = {}
    for hid in {*advocate, *sceptic}:
        a, s = advocate.get(hid, {}), sceptic.get(hid, {})
        row = {"id": hid}
        for f in FIELDS:
            vals = [float(r[f]) for r in (a, s) if (r.get(f) or "").strip()]
            # Only advocate scores: keep them. Both: the lower one. A dimension only the sceptic scored stays.
            row[f] = f"{min(vals):g}" if vals else ""
        row["evidence"] = " || ".join(r["evidence"] for r in (a, s) if r.get("evidence"))
        rows[hid] = row
    path = Path(out_dir) / "reviews-merged.csv"
    _write_csv(path, rows)
    return path


def history(log_path=None):
    """All logged reviews, oldest first."""
    path = Path(log_path or LOG)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
