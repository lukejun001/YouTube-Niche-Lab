"""Independent subject-demand triage, NOT a YouTube competition or revenue estimate."""

import math


def subject_screen(evidence):
    result = []
    for subject, sources in evidence.items():
        wiki = sources.get("wikimedia", {})
        hn = sources.get("hn", {})
        daily = wiki.get("recent_daily")
        momentum = wiki.get("momentum")
        # Sort by observed readership; show momentum independently. Missing is never zero.
        result.append(
            {
                "subject": subject,
                "recent_daily": daily,
                "prior_daily": wiki.get("prior_daily"),
                "momentum": momentum,
                "hn_recent_stories": hn.get("recent_stories"),
                "wiki_url": wiki.get("url"),
                "status": "subject signal available" if daily is not None else "unknown",
            }
        )
    return sorted(
        result,
        key=lambda r: (r["recent_daily"] is not None, r["recent_daily"] if r["recent_daily"] is not None else -1),
        reverse=True,
    )


RUBRIC = {
    "ai_advantage": "Can programmable visuals, simulations or original synthesis demonstrably improve the final video beyond cheap AI narration? Cite a prototype or concrete production plan.",
    "quality_gap": "Sample comparable successful AND weak videos. Cite links and explain a concrete, achievable improvement.",
    "entry_ease": "Can a new channel compete without an established audience, exclusive access, or costly equipment? Inspect small channels; record selection bias.",
    "creative_headroom": "Propose at least 10 meaningfully distinct episodes with a repeatable, non-template premise.",
    "production_economics": "Estimate hours and marginal cost for an original pilot; do not invent RPM or revenue.",
    "audience_demand": "Seek actual video-specific demand evidence, not solely Wikipedia or HN. Cite dated sources and describe sampling limitations.",
}


def review_packet(rows, evidence):
    return {
        "purpose": "Research instructions for an independent reviewer; not results",
        "rules": [
            "Use real current evidence; do not fabricate links or metrics.",
            "Leave a dimension blank if unsupported. Never infer low competition from missing search results.",
            "Do not reproduce competitors' scripts. Propose original pilot formats.",
            "Use YouTube API-derived metrics only if permitted; do not retain restricted data.",
        ],
        "scale": "0 poor, 5 excellent, blank unknown",
        "rubric": RUBRIC,
        "subjects": subject_screen(evidence),
        "hypotheses": [
            {
                "id": r["id"],
                "subject": r["subject"],
                "format": r["format"],
                "advantage": r["advantage"],
                "pilot": r["pilot"],
                "links": r["links"],
            }
            for r in rows
        ],
        "output": "Fill review-template.csv; include dated source links, reasoning and uncertainties in evidence.",
    }
