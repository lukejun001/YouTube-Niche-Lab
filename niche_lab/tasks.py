"""The chat's work queue: everything a chatbot must do to turn collected evidence into working ideas, one task
at a time, most valuable first. A chat only needs two tools: next_task and submit_task.

  describe_video     look at a competitor video's stills, record notes          -> stage 2 evidence
  check_breakouts    confirm which newcomer breakouts are really on topic        -> stage 1 evidence
  consider_candidate promote or decline a discovered topic with breakouts         -> new niches
  translate_queries  write the searches native speakers would type, for other-language market probes
  study_thumbnails   compare thumbnails of a niche's fastest videos with the rest (fetched, shown, not kept)
  review / sceptic   advocate and sceptic rubric reviews (again after new analyses)
  write_brief        the idea's plan: pitch, audience, angle, format, automation, 10+ episodes, pilot, risks

Task ids are stable ("review:sceptic:concept-x"), so a chat can stop anywhere and the next one continues.
"""

import json
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import activity, analyze, chat_review, gates, ideas, markets, performance, reddit, trends
from .concepts import add_concept, concepts
from .discovery import load as load_discovery


class Lab:
    """Where everything lives (overridable for tests)."""

    def __init__(self, ephemeral="ephemeral", output="output", state="state"):
        self.ephemeral, self.output, self.state = Path(ephemeral), Path(output), Path(state)
        self.analysis = self.ephemeral / "analysis"
        self.packet = self.output / "review-packet.json"
        self.log = self.state / "reviews-log.jsonl"
        self.labels = self.state / "breakout-labels.json"
        self.briefs = self.state / "briefs"
        self.decisions = self.state / "discovery" / "decisions.json"
        self.extra = self.state / "concepts-extra.json"
        self.thumbs = self.state / "thumbnail-notes"
        self.queries = self.state / "markets" / "queries.json"
        self.trends = self.state / "trends" / "trends.json"
        self.pipeline = self.state / "pipeline"

    def languages(self):
        from .pipeline import load_config
        cfg = load_config(self.pipeline)
        return cfg["market_languages"] if int(cfg["market_probes"]) else []

    def gates(self):
        try:
            return json.loads((self.output / "gates.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def rebuild(self):
        result = gates.evaluate(self.ephemeral, self.output, gates.load_goal(self.state / "goal.json"),
                                self.state / "pilots", self.log, labels_path=self.labels)
        gates.write(result, self.output, self.state / "findings" / "gates-history.jsonl")
        ideas.write_all(result, self.ephemeral, self.output, self.briefs)
        return result


def _decisions(lab):
    try:
        return json.loads(lab.decisions.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _priority(n):
    confirmed = sum(1 for b in n["newcomer_breakouts"] if b.get("confirmed"))
    return (n["stage_passed"], confirmed, len(n["newcomer_breakouts"]))


def queue(lab):
    """All open tasks, most valuable first: [(task_id, title)]."""
    out = []
    for w in analyze.pending(lab.analysis):
        out.append((f"describe_video:{w['video']}", f"Describe competitor video {w['video']}"))
    g = lab.gates()
    if not g:
        return out
    niches = sorted(g["niches"], key=_priority, reverse=True)
    for n in niches:
        if any(b.get("confirmed") is None for b in n["newcomer_breakouts"]):
            out.append((f"check_breakouts:{n['id']}", f"Check newcomer breakouts for {n['name']}"))
    decided = _decisions(lab)
    for p in sorted(load_discovery(lab.ephemeral / "discovery.json").get("probes", []),
                    key=lambda p: len(p.get("newcomer_breakouts", [])), reverse=True):
        if len(p.get("newcomer_breakouts", [])) >= 2 and p["topic"] not in decided:
            out.append((f"consider_candidate:{p['topic']}", f"Promote or decline discovered topic {p['topic']}"))
    langs = lab.languages()
    todo = markets.missing(langs, lab.queries) if langs else []
    if todo:
        out.append((f"translate_queries:{todo[0]}", f"Write {', '.join(markets.LANGUAGES[x] for x in langs)} YouTube "
                                                     f"searches for {len(todo)} niches"))
    log = chat_review.history(lab.log)
    perf = (performance.load(lab.ephemeral) or {}).get("niches", {})
    stale = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    for n in niches:
        if not n["newcomer_breakouts"] and not any(e["id"] == n["id"] for e in log):
            continue
        notes = ideas._read(lab.thumbs / f"{n['id']}.json")
        if (perf.get(n["concept"]) or {}).get("top") and (not notes or notes["written_at"] < stale):
            out.append((f"study_thumbnails:{n['id']}", f"Compare thumbnails of the best and other videos in {n['name']}"))
    for n in niches:
        if not n["newcomer_breakouts"] and n["stage_passed"] == 0 and not any(e["id"] == n["id"] for e in log):
            continue  # no evidence yet: reviewing now would be guesswork; it rejoins the queue when breakouts appear
        latest_analysis = max((a["analyzed_at"] or "" for a in gates._analyses(lab.ephemeral, n["concept"], 10**9)), default="")
        for role in chat_review.ROLES:
            mine = [e["saved_at"] for e in log if e["id"] == n["id"] and e["role"] == role]
            if not mine:
                out.append((f"review:{role}:{n['id']}", f"{role.title()} review of {n['name']}"))
            elif latest_analysis and max(mine) < latest_analysis[:19]:
                out.append((f"review:{role}:{n['id']}", f"{role.title()} re-review of {n['name']} (new competitor analyses)"))
    for n in niches:
        roles = {e["role"] for e in log if e["id"] == n["id"]}
        brief = ideas.load_brief(n["id"], lab.briefs)
        last_review = max((e["saved_at"] for e in log if e["id"] == n["id"]), default="")
        if roles >= set(chat_review.ROLES) and (not brief or brief["written_at"] < last_review):
            out.append((f"write_brief:{n['id']}", f"Write the plan for {n['name']}" + (" (reviews changed)" if brief else "")))
    return out


def describe(lab, task_id):
    """The task's instructions and material. Returns (text, image_paths)."""
    kind, _, key = task_id.partition(":")
    if kind == "describe_video":
        waiting = [w for w in analyze.pending(lab.analysis) if w["video"] == key]
        if not waiting:
            raise ValueError("That video has no stills waiting")
        w = waiting[0]
        m = json.loads(Path(w["folder"], "manifest.json").read_text(encoding="utf-8"))
        ctx = m.get("context", {})
        text = (f"TASK {task_id}\nLook at the stills of {m['url']} (in order, with times) and describe the video.\n"
                f"Context: {json.dumps({k: v for k, v in ctx.items() if k != 'transcript_opening'}, ensure_ascii=False)}\n"
                f"Transcript opening: {ctx.get('transcript_opening') or 'none'}\nGuidance: {m.get('guidance', '')}\n"
                "Submit: {hook, visuals, audio, structure, weakness (strings), footage_types (list), effort and "
                "confidence (low|medium|high), quality (0-5 integer), reviewer (your model name)}")
        return text, [Path(w["folder"], f["file"]) for f in m["frames"]]
    g = lab.gates() or {"niches": []}
    if kind == "check_breakouts":
        n = _niche(g, key)
        c = _concept(key)
        rows = [{k: b.get(k) for k in ("video", "title", "channel", "views", "channel_subscribers", "why", "url")}
                for b in n["newcomer_breakouts"] if b.get("confirmed") is None]
        return (f"TASK {task_id}\nNiche: {n['name']}. Premise: {c.get('premise')}\nSearch results include off-topic "
                "videos. For each video below decide whether it is really this niche (same audience and kind of "
                "video a channel in this niche would make). Open pages with your own tools if unsure.\n"
                + json.dumps(rows, indent=1, ensure_ascii=False)
                + "\nSubmit: {relevant: [video ids], irrelevant: [video ids]}"), []
    if kind == "consider_candidate":
        p = next((p for p in load_discovery(lab.ephemeral / "discovery.json").get("probes", []) if p["topic"] == key), None)
        if not p:
            raise ValueError("Unknown candidate")
        return (f"TASK {task_id}\nA probe of the topic '{key}' found newcomer breakouts:\n"
                + json.dumps(p["newcomer_breakouts"], indent=1, ensure_ascii=False)
                + "\nIf these show a real, recurring niche that an automated pipeline with original visuals could "
                "serve better, promote it. Submit either {promote: false, reason} or {promote: true, id, name, subject, "
                "premise, pilot, tools, query_a, query_b, stack_site, research_query} (query_a/query_b: YouTube "
                "searches for its competitors; stack_site: a Stack Exchange site id such as physics)."), []
    if kind == "translate_queries":
        langs = lab.languages()
        todo = markets.missing(langs, lab.queries)[:8]
        if not todo:
            raise ValueError("Every niche already has its other-language searches")
        have = markets.load_queries(lab.queries)
        rows = [{"id": c["id"], "name": c["name"], "premise": c["premise"], "english_searches": [c["query_a"], c["query_b"]],
                 "still_needed": [x for x in langs if x not in have.get(c["id"], {})]}
                for c in concepts() if c["id"] in todo]
        return (f"TASK {task_id}\nFor each niche below, write the YouTube search a native speaker of each language "
                "would actually type to find this kind of video: natural wording, the terms people really use there "
                "(often English loanwords), not a word-for-word translation. 2-6 words each.\nLanguages: "
                + ", ".join(f"{x} ({markets.LANGUAGES[x]})" for x in langs) + "\n"
                + json.dumps(rows, indent=1, ensure_ascii=False)
                + "\nSubmit: {queries: {niche_id: {language_code: search}}, reviewer}"), []
    if kind == "study_thumbnails":
        n = _niche(g, key)
        rows = [r for r in performance.records(lab.ephemeral) if n["concept"] in (r.get("concepts") or [])
                and r.get("thumbnail") and isinstance(r.get("views_per_day"), (int, float))]
        rows.sort(key=lambda r: r["views_per_day"], reverse=True)
        picks = [("TOP", r) for r in rows[:6]] + [("REST", r) for r in rows[-6:] if r not in rows[:6]]
        images, labels = [], []
        for tag, r in picks:
            try:  # public thumbnail, fetched for this look only and never written to disk
                with urllib.request.urlopen(urllib.request.Request(r["thumbnail"], headers={"User-Agent": "NicheLab/0.6"}),
                                            timeout=10) as resp:
                    images.append(resp.read(400_000))
                labels.append(f"{tag}: {r['title']} ({r['views_per_day']:,.0f} views/day)")
            except OSError:
                continue
        if not images:
            raise ValueError("No thumbnails could be fetched")
        return (f"TASK {task_id}\nThumbnails of {n['name']} videos in this order:\n" + "\n".join(
            f"{i + 1}. {x}" for i, x in enumerate(labels))
            + "\nCompare the TOP group (fastest views per day) with the REST: faces, text (how many words), colours, "
            "contrast, composition, curiosity gap, consistency with the title. Submit: {top_patterns, rest_patterns, "
            "takeaways (what a new channel's thumbnails here should do), reviewer}"), images
    if kind == "review":
        role, _, hid = key.partition(":")
        n = _niche(g, hid)
        extra = {"stage_passed": n["stage_passed"], "newcomer_breakouts": n["newcomer_breakouts"],
                 "what_the_best_videos_have_in_common": (performance.load(lab.ephemeral) or {}).get("niches", {}).get(n["concept"]),
                 "thumbnail_notes": ideas._read(lab.thumbs / f"{hid}.json"),
                 "reddit_last_month": reddit.load(lab.ephemeral).get(n["concept"]),
                 "newcomer_rhythm_and_comment_activity": (activity.load(lab.ephemeral).get("niches") or {}).get(n["concept"]),
                 "other_languages": markets.for_concept(markets.load(lab.ephemeral), n["concept"]),
                 "search_interest_google_trends": [trends.sentence(t) for t in
                                                   trends.for_concept(trends.load(lab.trends), n["concept"])],
                 "competitor_study": ideas.competitor_study(lab.ephemeral, n["concept"]),
                 "checks": [x for s in ("stage1", "stage2") for x in n[s]]}
        return (f"TASK {task_id}\n" + chat_review.prompt(hid, lab.packet, role, extra)
                + "\nSubmit: {dimensions: {dimension: {score, reasoning, sources}}, summary, uncertainties, "
                "pilot_ideas, reviewer}"), []
    if kind == "write_brief":
        n = _niche(g, key)
        evidence = (lab.output / "ideas" / f"{n['concept']}.md")
        text = evidence.read_text(encoding="utf-8") if evidence.is_file() else json.dumps(n, ensure_ascii=False)[:6000]
        return (f"TASK {task_id}\nWrite the complete plan for this idea from its evidence below. Be concrete and "
                "honest: where evidence is thin, say so in risks. Fields:\n"
                + json.dumps(ideas.BRIEF_HELP, indent=1) + "\n\nEVIDENCE:\n" + text
                + "\nSubmit: {" + ", ".join(ideas.TEXT_FIELDS) + ", episodes: [10+ titles], reviewer}"), []
    raise ValueError(f"Unknown task {task_id}")


def submit(lab, task_id, result):
    """Save a task's result and rebuild gates and dossiers. Returns a short confirmation."""
    if not isinstance(result, dict):
        raise ValueError("result must be an object")
    kind, _, key = task_id.partition(":")
    reviewer = str(result.get("reviewer") or "a chatbot")
    if kind == "describe_video":
        notes = {k: result.get(k) for k in ("hook", "visuals", "audio", "structure", "weakness", "footage_types",
                                            "effort", "quality", "confidence")}
        analyze.save_notes(lab.analysis, key, notes, author=reviewer)
    elif kind == "check_breakouts":
        gates.label_breakouts(key, result.get("relevant") or (), result.get("irrelevant") or (), lab.labels)
    elif kind == "consider_candidate":
        decided = _decisions(lab)
        if result.get("promote"):
            c = add_concept(result, lab.extra, origin=f"discovery probe: {key}")
            decided[key] = "promoted as " + c["id"]
        else:
            decided[key] = "declined: " + str(result.get("reason", ""))[:200]
        lab.decisions.parent.mkdir(parents=True, exist_ok=True)
        lab.decisions.write_text(json.dumps(decided, indent=2, ensure_ascii=False), encoding="utf-8")
    elif kind == "review":
        role, _, hid = key.partition(":")
        chat_review.save(hid, result.get("dimensions") or {}, str(result.get("summary", "")),
                         str(result.get("uncertainties", "")), result.get("pilot_ideas") or (), reviewer,
                         lab.packet, role=role, log_path=lab.log)
    elif kind == "write_brief":
        ideas.save_brief(key, result, lab.briefs, reviewer)
    elif kind == "translate_queries":
        stored = markets.save_queries(result.get("queries") or {}, lab.queries)
        if not stored:
            raise ValueError("No searches submitted")
    elif kind == "study_thumbnails":
        notes = {k: str(result.get(k, "")).strip() for k in ("top_patterns", "rest_patterns", "takeaways")}
        if not all(notes.values()):
            raise ValueError("Submit top_patterns, rest_patterns and takeaways")
        lab.thumbs.mkdir(parents=True, exist_ok=True)
        (lab.thumbs / f"{key}.json").write_text(json.dumps(notes | {
            "reviewer": reviewer, "written_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2,
            ensure_ascii=False), encoding="utf-8")
    else:
        raise ValueError(f"Unknown task {task_id}")
    lab.rebuild()
    left = queue(lab)
    return f"Saved {task_id}. {len(left)} tasks left" + (f"; next: {left[0][0]}" if left else ".")


def _niche(g, hid):
    n = next((n for n in g["niches"] if n["id"] == hid), None)
    if n is None:
        raise ValueError(f"Unknown niche {hid}")
    return n


def _concept(hid):
    return next((c for c in concepts() if "concept-" + c["id"] == hid), {})
