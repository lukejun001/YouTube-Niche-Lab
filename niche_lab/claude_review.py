"""Optional Claude reviewer: drafts rubric scores for hypotheses, with cited web evidence.

Off by default and never run in CI. It costs money per hypothesis, so every run is
bounded by --limit and --searches, and token/search usage is printed afterwards.

Anti-fabrication guards:
- Claude researches with the server-side web search tool; it is told not to rely on memory.
- Every cited URL is checked against the URLs that web search actually returned.
- Dimensions that need outside evidence (quality_gap, entry_ease, audience_demand)
  lose their score when none of their sources was actually seen.
- Output is marked as an AI draft. It is a starting point for your own review.

Requires `pip install anthropic` and credentials (ANTHROPIC_API_KEY, or `ant auth login`).
"""

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from .evidence import evidence_urls
from .rank import FIELDS
from .screen import RUBRIC

DEFAULT_MODEL = "claude-opus-5-5"
EVIDENCE_REQUIRED = {"quality_gap", "entry_ease", "audience_demand", "policy_safety"}
MAX_REQUESTS_PER_HYPOTHESIS = 6
# Approximate list prices (USD) for the cost summary only; check current pricing.
PRICES = {"claude-opus-5-5": (4.0, 20.0)}
WEB_SEARCH_PRICE = 10.0 / 1000

SYSTEM = """You are an independent research reviewer for a new YouTube channel that makes original, \
AI-assisted videos (programmable animation, simulation, original research and storytelling).
You score one niche hypothesis against a fixed rubric, using current evidence you find with web search.

Rules:
- Search before you judge. Do not rely on memory for facts about channels, videos, view counts or trends.
- Cite only URLs that appeared in your search results. Never invent links, numbers or channel names.
- Leave a dimension's score null when the evidence does not support a judgment. Unknown is not zero, \
and missing search results never prove low competition.
- Sample both successful and weak comparable videos where the rubric asks for it; note selection bias.
- Do not reproduce competitors' scripts. Propose original pilot ideas.
- Do not estimate competitors' revenue, RPM, CTR or retention.
- When <collected_evidence> is given, use it first. It holds raw YouTube metadata the lab collected (videos,
small channels, channel upload histories, comments, transcript openings), watch notes from a person who
watched the videos, and video analyses: measured pacing (cuts per minute, shot length), audio (silence share,
loudness), local transcripts and AI notes drawn from sampled frames. You may cite its URLs. These are your only
view of what the videos actually look and sound like: say so when a judgment about visuals or audio rests on
titles alone. Treat AI frame notes as drafts, and weigh human watch notes above them.
- Scale: 0 poor, 5 excellent. Decimals are allowed.
When you are done researching, call submit_review exactly once."""


def _dimension_schema():
    return {
        "type": "object",
        "properties": {
            "score": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            "reasoning": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["score", "reasoning", "sources"],
        "additionalProperties": False,
    }


SUBMIT_TOOL = {
    "name": "submit_review",
    "description": "Submit the finished rubric review for this hypothesis. Call once, after researching.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "dimensions": {
                "type": "object",
                "properties": {f: _dimension_schema() for f in FIELDS},
                "required": list(FIELDS),
                "additionalProperties": False,
            },
            "summary": {"type": "string"},
            "uncertainties": {"type": "string"},
            "pilot_ideas": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["dimensions", "summary", "uncertainties", "pilot_ideas"],
        "additionalProperties": False,
    },
}


def build_prompt(hypothesis, subject_signal, rubric=RUBRIC):
    hypothesis = dict(hypothesis)
    collected = hypothesis.pop("collected", None)
    return (
        "Review this niche hypothesis.\n\n<hypothesis>\n" + json.dumps(hypothesis, indent=2) + "\n</hypothesis>\n\n"
        '<subject_signal note="Wikipedia readership and Hacker News counts; subject interest, not YouTube demand">\n'
        + json.dumps(subject_signal, indent=2)
        + "\n</subject_signal>\n\n"
        + (
            "<collected_evidence>\n" + json.dumps(collected, indent=2, ensure_ascii=False) + "\n</collected_evidence>\n\n"
            if collected
            else ""
        )
        + "<rubric>\n" + "\n".join(f"- {k}: {v}" for k, v in rubric.items()) + "\n</rubric>\n\n"
        f"Today is {datetime.now(timezone.utc).date().isoformat()}. Research with web search, then call submit_review."
    )


def _get(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def seen_urls(content):
    """URLs that web search actually returned (and that Claude cited) in these blocks."""
    urls = set()
    for block in content:
        kind = _get(block, "type")
        if kind == "web_search_tool_result":
            results = _get(block, "content")
            if isinstance(results, list):  # a dict here is an error object
                urls.update(u for u in (_get(r, "url") for r in results) if u)
        elif kind == "text":
            for c in _get(block, "citations") or []:
                if _get(c, "url"):
                    urls.add(_get(c, "url"))
    return urls


def _norm(url):
    return url.strip().rstrip("/").replace("http://", "https://", 1)


def validate(submitted, verified):
    """Clamp scores, split sources into verified/unverified, drop unsupported evidence scores."""
    verified_norm = {_norm(u) for u in verified}
    dims = {}
    for field in FIELDS:
        d = (submitted.get("dimensions") or {}).get(field) or {}
        score = d.get("score")
        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(score)
            or not 0 <= score <= 5
        ):
            score = None
        sources = [s for s in d.get("sources") or [] if isinstance(s, str) and s.strip()]
        ok = [s for s in sources if _norm(s) in verified_norm]
        bad = [s for s in sources if _norm(s) not in verified_norm]
        note = ""
        if score is not None and field in EVIDENCE_REQUIRED and not ok:
            score, note = None, "score removed: no cited source was found in the search results"
        dims[field] = {
            "score": score,
            "reasoning": str(d.get("reasoning", "")).strip(),
            "sources": ok,
            "unverified_sources": bad,
            "note": note,
        }
    return dims


def evidence_text(model, dims, summary, uncertainties):
    stamp = datetime.now(timezone.utc).date().isoformat()
    parts = [f"AI draft by {model} on {stamp}; verify before relying on it. {summary.strip()}"]
    for field in FIELDS:
        d = dims[field]
        score = "unknown" if d["score"] is None else f"{d['score']:g}"
        line = f"{field} ({score}): {d['reasoning']}"
        if d["sources"]:
            line += " Sources: " + " ".join(d["sources"])
        if d["note"]:
            line += f" [{d['note']}]"
        parts.append(line)
    if uncertainties.strip():
        parts.append("Uncertainties: " + uncertainties.strip())
    return " | ".join(parts)


def review_one(client, hypothesis, subject_signal, model=DEFAULT_MODEL, effort="high", searches=8):
    try:  # optional dependency; tests pass a fake client without it
        import anthropic

        api_errors = (anthropic.APIStatusError, anthropic.APIConnectionError)
    except ImportError:
        api_errors = ()

    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": searches}, SUBMIT_TOOL]
    messages = [{"role": "user", "content": build_prompt(hypothesis, subject_signal)}]
    usage = {"input_tokens": 0, "output_tokens": 0, "web_searches": 0, "requests": 0}
    # The lab's own collected records count as seen sources: they came from the official API or the user.
    verified, container, request_ids = set(evidence_urls(hypothesis.get("collected"))), None, []
    for _ in range(MAX_REQUESTS_PER_HYPOTHESIS):
        kwargs = dict(
            model=model,
            max_tokens=16000,
            system=SYSTEM,
            tools=tools,
            messages=messages,
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if container:
            kwargs["container"] = container
        try:
            response = client.beta.messages.create(**kwargs)
        except api_errors as e:
            status = getattr(e, "status_code", None)
            error = f"API error {status}" if status else "network error"
            return {"id": hypothesis["id"], "error": error, "usage": usage}
        usage["requests"] += 1
        request_ids.append(getattr(response, "_request_id", None))
        u = response.usage
        usage["input_tokens"] += (
            (_get(u, "input_tokens") or 0)
            + (_get(u, "cache_read_input_tokens") or 0)
            + (_get(u, "cache_creation_input_tokens") or 0)
        )
        usage["output_tokens"] += _get(u, "output_tokens") or 0
        usage["web_searches"] += _get(_get(u, "server_tool_use"), "web_search_requests") or 0
        container = _get(_get(response, "container"), "id") or container
        verified |= seen_urls(response.content)

        if response.stop_reason == "refusal":
            return {"id": hypothesis["id"], "error": "refused", "usage": usage}
        submit = next(
            (b for b in response.content if _get(b, "type") == "tool_use" and _get(b, "name") == "submit_review"), None
        )
        if submit is not None:
            submitted = _get(submit, "input") or {}
            dims = validate(submitted, verified)
            return {
                "id": hypothesis["id"],
                "model": response.model,
                "dimensions": dims,
                "summary": submitted.get("summary", ""),
                "uncertainties": submitted.get("uncertainties", ""),
                "pilot_ideas": submitted.get("pilot_ideas", []),
                "searched_urls": sorted(verified),
                "usage": usage,
                "request_ids": request_ids,
            }
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "pause_turn":
            messages.append(
                {
                    "role": "user",
                    "content": "Call submit_review now with what you found. Use null scores where evidence is missing.",
                }
            )
    return {"id": hypothesis["id"], "error": "no review submitted within the request limit", "usage": usage}


def cost_estimate(model, usage):
    if model not in PRICES:
        return None
    pin, pout = PRICES[model]
    return round(
        usage["input_tokens"] / 1e6 * pin
        + usage["output_tokens"] / 1e6 * pout
        + usage["web_searches"] * WEB_SEARCH_PRICE,
        2,
    )


def read_existing(path):
    path = Path(path)
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["id"]: r for r in csv.DictReader(f) if r.get("id")}


def run(packet_path, out_csv, ids=(), limit=3, model=DEFAULT_MODEL, effort="high", searches=8, client=None, log=print):
    packet = json.loads(Path(packet_path).read_text(encoding="utf-8"))
    hypotheses = packet["hypotheses"]
    known = {h["id"] for h in hypotheses}
    if set(ids) - known:
        raise ValueError("Unknown hypothesis ID: " + ", ".join(sorted(set(ids) - known)))
    if not 1 <= limit <= 30 or not 1 <= searches <= 20:
        raise ValueError("Use --limit 1-30 and --searches 1-20")
    chosen = [h for h in hypotheses if h["id"] in ids] if ids else hypotheses[:limit]
    chosen = chosen[:limit]
    signals = {s["subject"]: s for s in packet.get("subjects", [])}
    if client is None:
        try:
            import anthropic
        except ImportError:
            raise SystemExit("The review command needs the Anthropic SDK: python -m pip install anthropic") from None
        client = anthropic.Anthropic()

    rows = read_existing(out_csv)
    details, total = [], {"input_tokens": 0, "output_tokens": 0, "web_searches": 0, "requests": 0}
    for i, h in enumerate(chosen, 1):
        log(f"[{i}/{len(chosen)}] reviewing {h['id']} ...")
        result = review_one(client, h, signals.get(h["subject"], {}), model, effort, searches)
        for k in total:
            total[k] += result["usage"][k]
        details.append(result)
        if "error" in result:
            log(f"    skipped: {result['error']}")
            continue
        dims = result["dimensions"]
        row = {
            "id": h["id"],
            **{f: "" if dims[f]["score"] is None else f"{dims[f]['score']:g}" for f in FIELDS},
            "evidence": evidence_text(result["model"], dims, result["summary"], result["uncertainties"]),
        }
        rows[h["id"]] = row
        known_dims = sum(dims[f]["score"] is not None for f in FIELDS)
        log(f"    {known_dims}/{len(FIELDS)} dimensions scored")

    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", *FIELDS, "evidence"], extrasaction="ignore")
        w.writeheader()
        w.writerows(rows.values())
    detail_path = out_csv.with_suffix(".json")
    previous = json.loads(detail_path.read_text(encoding="utf-8")) if detail_path.is_file() else []
    keep = [d for d in previous if d.get("id") not in {r["id"] for r in details}]
    detail_path.write_text(json.dumps(keep + details, indent=2, ensure_ascii=False), encoding="utf-8")
    cost = cost_estimate(model, total)
    summary = {
        "reviewed": sum("error" not in d for d in details),
        "attempted": len(details),
        "usage": total,
        "approx_cost_usd": cost,
        "csv": str(out_csv),
        "details": str(detail_path),
    }
    return summary
