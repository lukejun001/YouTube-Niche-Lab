"""Working ideas, end to end: one dossier per niche in output/ideas/, from evidence to a production plan.

The evidence half is assembled by the lab on every run (stage checks, confirmed newcomer breakouts, interest
signals, viewer requests, competitor measurements and notes, review scores). The plan half (pitch, audience,
angle, format, automation plan, 10+ episodes, pilot outline, title and thumbnail angles, risks, kill criteria)
is written by a chatbot and kept in state/briefs/ (our own text). output/ideas/README.md ranks every idea by
how far its evidence has got, so the strongest complete ideas are always at the top.
"""

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from .concepts import concepts

BRIEFS = Path("state/briefs")
TEXT_FIELDS = ("pitch", "audience", "angle", "format", "automation_plan", "pilot", "titles_thumbnails", "risks",
               "kill_criteria")
BRIEF_HELP = {
    "pitch": "One sentence: the channel and why someone would subscribe.",
    "audience": "Who watches, what they already watch, what they are missing.",
    "angle": "What this channel does that the competitors studied do not (the quality gap, made concrete).",
    "format": "Episode structure, length, cadence; Shorts or long-form.",
    "automation_plan": "What the automated pipeline produces (visuals, simulation, voice, edit), what a person still "
                       "does, and hours per video.",
    "pilot": "The first video: hook (first 15 s), beats, payoff, and why it can travel without an audience.",
    "titles_thumbnails": "Three title and thumbnail angles for the pilot.",
    "risks": "The sceptic's strongest objections and policy risks (inauthentic content, synthetic voice).",
    "kill_criteria": "Pilot results that would end this idea, in the goal's terms.",
    "episodes": "At least 10 distinct episode titles (a list).",
}


def save_brief(hypothesis_id, brief, folder=None, author="a chatbot"):
    folder = Path(folder or BRIEFS)
    missing = [f for f in TEXT_FIELDS if not str(brief.get(f, "")).strip()]
    episodes = [str(e).strip() for e in brief.get("episodes") or [] if str(e).strip()]
    if missing or len(episodes) < 10:
        raise ValueError(f"Brief needs {list(TEXT_FIELDS)} and 10+ episodes; missing {missing}, "
                         f"{len(episodes)} episodes")
    data = {f: str(brief[f]).strip() for f in TEXT_FIELDS} | {
        "episodes": episodes, "author": author, "written_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{hypothesis_id}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def load_brief(hypothesis_id, folder=None):
    path = Path(folder or BRIEFS) / f"{hypothesis_id}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def competitor_study(ephemeral, concept_id):
    """Measurements and notes from analyzed competitor videos of one concept."""
    rows = []
    folder = Path(ephemeral) / "analysis"
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            a = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (a.get("context") or {}).get("concept_id") != concept_id:
            continue
        m, t, n = a.get("measurements") or {}, a.get("transcript") or {}, (a.get("ai_notes") or {}).get("notes") or {}
        rows.append({"video": a.get("video"), "url": a.get("url"), "title": (a.get("context") or {}).get("title"),
                     "minutes": round((m.get("duration_seconds") or 0) / 60, 1), "cuts_per_minute": m.get("cuts_per_minute"),
                     "words_per_minute": t.get("words_per_spoken_minute"), "loudness": m.get("integrated_lufs"),
                     "quality": n.get("quality"), "effort": n.get("effort"), "footage": n.get("footage_types"),
                     "weakness": n.get("weakness"), "hook": n.get("hook")})

    def med(key):
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        return round(statistics.median(vals), 1) if vals else None
    return {"videos": rows, "median": {k: med(k) for k in ("minutes", "cuts_per_minute", "words_per_minute", "quality")}}


def _fmt(v):
    return "unknown" if v is None else (f"{v:,}" if isinstance(v, int) else str(v))


def render(niche, signal, requests, study, brief, coverage, perf=None, thumbs=None, reddit=None, activity=None,
           languages=None, english=None, trend=None):
    """Markdown dossier for one niche (a gates.json entry)."""
    hid = niche["id"]
    c = next((c for c in concepts() if "concept-" + c["id"] == hid), {})
    lines = [f"# {niche['name']}", "",
             f"**Stages passed: {niche['stage_passed']}/3.** {niche['verdict']}  ",
             f"**Next:** {niche['next']}  ", f"Origin: {niche.get('origin', 'curated')}. Premise: {c.get('premise', '')}", ""]
    if brief:
        lines += ["## The idea", "", f"**Pitch.** {brief['pitch']}", "", f"**Audience.** {brief['audience']}", "",
                  f"**Angle (the gap).** {brief['angle']}", "", f"**Format.** {brief['format']}", "",
                  f"**Automation plan.** {brief['automation_plan']}", "", "**Episodes.**", ""]
        lines += [f"{i}. {e}" for i, e in enumerate(brief["episodes"], 1)]
        lines += ["", f"**Pilot.** {brief['pilot']}", "", f"**Titles and thumbnails.** {brief['titles_thumbnails']}", "",
                  f"**Risks.** {brief['risks']}", "", f"**Kill criteria.** {brief['kill_criteria']}", "",
                  f"_Plan written by {brief['author']} on {brief['written_at'][:10]}._", ""]
    else:
        lines += ["## The idea", "", "_No plan yet: a chat writes it (task write_brief)._", ""]
    lines += ["## Evidence", "", "### Stage checks", ""]
    for s in ("stage1", "stage2", "stage3"):
        lines += [f"- {'PASS' if x['ok'] else 'open'} - {x['check']}: {x['detail']}" for x in niche[s]]
    lines += ["", "### Newcomer breakouts (small or young channels, recent videos past the view bar)", ""]
    lines += [f"- [{b['title']}]({b['url']}): {_fmt(b['views'])} views, channel {_fmt(b['channel_subscribers'])} "
              f"subscribers ({b['why']}){'' if b.get('confirmed') else ' - not yet confirmed on topic'}"
              for b in niche["newcomer_breakouts"]] or ["- none seen yet"]
    lines += ["", "### What the best videos here have in common", ""]
    perf = perf or {}
    if perf.get("patterns"):
        lines.append(f"Top {perf['top_size']} of {perf['n']} videos by views per day since upload, compared with the rest "
                     "(patterns to test, not causes):")
        lines += [f"- {p}" for p in perf["patterns"]]
    else:
        lines.append(f"- not enough videos yet ({perf.get('n', 0)} long-form videos with views per day; a pattern needs 6+)")
    fm = perf.get("formats")
    if fm:
        lf, sh = fm["long-form"], fm["short"]
        lines.append(f"- Formats seen: {lf['videos']} long-form (median {_fmt(lf['median_views_per_day'])} views/day), "
                     f"{sh['videos']} Shorts (median {_fmt(sh['median_views_per_day'])} views/day). The comparison above "
                     "uses long-form only; Shorts are guessed from length and #shorts tags.")
    if perf.get("shorts_patterns"):
        lines += ["", "Shorts only:"] + [f"- {p}" for p in perf["shorts_patterns"]]
    if thumbs:
        lines += ["", f"Thumbnails (chat study, {thumbs['written_at'][:10]}): top: {thumbs['top_patterns']} Rest: "
                  f"{thumbs['rest_patterns']} Takeaways: {thumbs['takeaways']}"]
    if perf.get("top"):
        audited = any(t.get("views_per_subscriber") is not None for t in perf["top"])
        head = "| Video | Views | Days old | Views/day | Length |" + (" Views per subscriber | x channel's usual |" if audited else "")
        lines += ["", head, "|---" * (head.count("|") - 1) + "|"]
        lines += [f"| [{(t['title'] or '')[:60]}]({t['url']}) | {_fmt(t['views'])} | {_fmt(t.get('age_days'))} | "
                  f"{_fmt(t['views_per_day'])} | {t.get('length') or '?'} |"
                  + (f" {_fmt(t.get('views_per_subscriber'))} | {_fmt(t.get('times_channel_median'))} |" if audited else "")
                  for t in perf["top"]]
        lines.append("_Views are YouTube's public counts. Views per day (views divided by days since upload) and any "
                     "ratios are the lab's own simple calculations from them, not YouTube figures._")
    act = activity or {}
    lines += ["", "### How the newcomer channels post", ""]
    for ch in act.get("newcomer_channels", []):
        capped = ch["sample_truncated"] and ch["uploads_last_90_days"] == ch["uploads_sampled"]
        gap = ch["median_days_between_uploads"]
        every = ("no gap measured" if gap is None else "more than once a day" if gap < 1
                 else f"about every {_fmt(gap)} days")
        hits = (f"none of its uploads is 14+ days old yet" if not ch["hits_checked"] else
                f"{ch['hits']} of {ch['hits_checked']} uploads (14+ days old) passed {ch['hit_views']:,} views")
        lines.append(f"- {ch['channel'].strip()}: {ch['uploads_last_90_days']}{'+' if capped else ''} uploads in the last "
                     f"90 days, {every}; {hits} ({ch['pattern']}); {ch['shorts']} Shorts and {ch['long_form']} "
                     f"long-form in the {ch['uploads_sampled']} uploads checked")
    if act.get("newcomer_channels"):
        lines.append(f"- Typical gap between uploads: {_fmt(act['newcomer_median_days_between_uploads'])} days. Repeat hits "
                     f"(2+ uploads past the bar) at {act['newcomers_with_repeat_hits']} of {len(act['newcomer_channels'])} "
                     "channels: repeat hits suggest the niche, not luck, carried them.")
    else:
        lines.append("- no upload histories yet (collected for channels with newcomer breakouts)")
    lines += ["", "### Is the audience still active?", ""]
    if act.get("comments_fetched"):
        lines.append(f"- {act['comments_last_30_days']} of {act['comments_fetched']} fetched comments on "
                     f"{len(act['comment_videos'])} videos were posted in the last 30 days (top comments, so older "
                     "ones are over-represented)")
        lines += [f"- [{(m['title'] or m['video'])[:70]}]({m['url']}): newest comment {_fmt(m['newest_days_ago'])} days "
                  f"old, {m['last_30_days']} of {m['comments']} in the last 30 days" for m in act["comment_videos"][:5]]
    else:
        lines.append("- no comments fetched yet")
    lines += ["", "### Other languages", ""]
    if languages:
        from .markets import LANGUAGES
        for m in languages:
            lines.append(f"- {LANGUAGES.get(m['language'], m['language'])} (search \"{m['query']}\", {m['as_of'][:10]}): "
                         f"{m['results']} results from {m['channels']} channels, {m['in_language']} marked as "
                         f"{LANGUAGES.get(m['language'], m['language'])}; {m['newcomer_breakout_count']} newcomer "
                         f"breakouts; median {_fmt(m['median_views_per_day'])} views/day")
            lines += [f"  - [{b['title'][:80]}]({b['url']}): {_fmt(b['views'])} views ({b['why']})"
                      for b in m["newcomer_breakouts"][:2]]
        if english:
            lines.append(f"- English for comparison (every search so far): {english['videos']} videos from "
                         f"{english['channels']} channels, {len(niche['newcomer_breakouts'])} newcomer breakouts, median "
                         f"{_fmt(english['median_views_per_day'])} views/day")
        lines.append("_One search per language is a small sample: compare roughly. A language with newcomer breakouts "
                     "and few channels is worth a dubbed pilot._")
    else:
        lines.append("- not probed yet (a chat writes the searches in task translate_queries; the pipeline then "
                     "probes a few each run)")
    lines += ["", "### Competitor study", ""]
    med = study["median"]
    lines.append(f"{len(study['videos'])} videos analyzed. Median: {_fmt(med['minutes'])} min, {_fmt(med['cuts_per_minute'])} "
                 f"cuts/min, {_fmt(med['words_per_minute'])} spoken words/min, quality {_fmt(med['quality'])}/5.")
    lines += [f"- {v['title'] or v['video']}: weakness: {v['weakness']}" for v in study["videos"] if v.get("weakness")]
    if reddit:
        lines += ["", "### Reddit (last month, top posts)", "",
                  f"- {reddit['posts']} posts{' (more exist)' if reddit['more_than_shown'] else ''}; median score "
                  f"{_fmt(reddit['median_score'])}, median comments {_fmt(reddit['median_comments'])}",
                  "- Communities: " + ", ".join(f"r/{c['name']} ({_fmt(c['subscribers'])} members, {c['posts']} posts)"
                                                for c in reddit["communities"][:5])]
        lines += [f"- Asked: [{q['title'][:120]}]({q['url']}) ({q['score']} points)" for q in reddit["questions"][:4]]
        lines += [f"- Wants a video or explanation: [{q['title'][:120]}]({q['url']})" for q in reddit["requests"][:3]]
        lines += [f"- Shared a YouTube video: [{q['title'][:100]}]({q['url']}) ({q['score']} points)"
                  for q in reddit["youtube_shared"][:4]]
    lines += ["", "### Search interest (Google Trends)", ""]
    if trend:
        from .trends import sentence
        lines += [f"- {sentence(t)}" for t in trend]
        lines.append("_Trends numbers are relative (0-100 within one download): direction matters, they are not search "
                     "counts, and levels from different downloads can't be compared._")
    else:
        lines.append("- no Trends download imported yet (a chat gives the links with trends_links)")
    lines += ["", "### Interest outside YouTube", ""]
    w = (signal or {}).get("wikipedia")
    lines.append(f"- Wikipedia ({(signal or {}).get('article') or 'no article'}): "
                 + (f"{w['recent_daily']:,.0f} readers/day, {w['momentum']:+.0%} vs the prior 28 days" if w and w.get("momentum") is not None
                    else "no data"))
    h = (signal or {}).get("hacker_news")
    lines.append(f"- Hacker News: {h['recent_stories']} stories in the last 28 days ({h['prior_stories']} before)" if h else "- Hacker News: no data")
    lines += ["", "### Viewer requests", ""]
    lines += [f"- \"{r['text'][:200]}\" ({r['likes']} likes, [video]({r['url']}))" for r in requests] or ["- none collected yet"]
    lines += ["", "### Review scores (lower of advocate and sceptic)", ""]
    lines += [f"- {k}: {_fmt(v)}" for k, v in niche["score_used"].items()]
    lines += ["", f"_Evidence: {coverage['snapshots']} snapshots over {coverage['span_days']} days; generated "
              f"{datetime.now(timezone.utc).date().isoformat()}. YouTube records older than 30 days are removed._"]
    return "\n".join(lines) + "\n"


def write_all(gates_result, ephemeral="ephemeral", output="output", briefs=None):
    """Render every dossier and the ranked index. Returns counts."""
    from .discovery import comment_requests
    from .performance import load as load_performance
    from . import activity as activity_mod, markets, trends
    from .reddit import load as load_reddit
    from .snapshots import observations
    from .signals import load as load_signals

    folder = Path(output) / "ideas"
    folder.mkdir(parents=True, exist_ok=True)
    signals = load_signals(output)
    requests = comment_requests(ephemeral)
    perf = (load_performance(ephemeral) or {}).get("niches", {})
    reddit = load_reddit(ephemeral)
    activity = (activity_mod.load(ephemeral).get("niches") or {})
    market_data = markets.load(ephemeral)
    seen = observations(ephemeral) if market_data.get("probes") else {}
    thumbs_dir = Path(briefs or BRIEFS).parent / "thumbnail-notes"
    trend_data = trends.load(Path(briefs or BRIEFS).parent / "trends" / "trends.json")
    index = ["# Niche ideas", "", f"Goal: {gates_result['goal']['success']}", "",
             "Ranked by stages passed. An idea is complete when it has a plan and evidence; it is proven only at 3/3.", "",
             "| Idea | Stages | Plan | Verdict | Next step |", "|---|---|---|---|---|"]
    complete = 0
    for n in gates_result["niches"]:
        brief = load_brief(n["id"], briefs)
        complete += bool(brief)
        text = render(n, signals.get(n["concept"]), [r for r in requests if n["concept"] in r["concepts"]][:5],
                      competitor_study(ephemeral, n["concept"]), brief, gates_result["evidence"],
                      perf.get(n["concept"]), _read(thumbs_dir / f"{n['id']}.json"), reddit.get(n["concept"]),
                      activity.get(n["concept"]), markets.for_concept(market_data, n["concept"]),
                      markets.english_baseline(seen, n["concept"]) if seen else None,
                      trends.for_concept(trend_data, n["concept"]))
        (folder / f"{n['concept']}.md").write_text(text, encoding="utf-8")
        index.append(f"| [{n['name']}]({n['concept']}.md) | {n['stage_passed']}/3 | {'yes' if brief else 'needed'} | "
                     f"{n['verdict']} | {n['next'][:120]} |")
    (folder / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    return {"ideas": len(gates_result["niches"]), "with_plan": complete, "folder": str(folder)}
