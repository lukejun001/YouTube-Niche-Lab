"""One unattended pass of the whole lab, suitable for a schedule or for a chatbot to start.

Stages: check -> prune (YouTube data older than 30 days) -> scout (every concept; archived as a dated snapshot,
so evidence accumulates over weeks) -> collect (comments, newcomer channels' upload history) -> discover (comment
requests, Wikipedia reader neighbours, a few budgeted probes of new topics) -> markets (a few searches in other languages, rotating) -> signals (Wikipedia readership and
Hacker News per concept) -> analyze (download, measure, transcribe, keep stills, delete) -> report (with advocate
and sceptic reviews merged) -> ideas (stage 1-3 checks against your goal, one dossier per niche in output/ideas/)
-> tasks (what a chat should do next: describe, check, review, write plans). Scheduled daily, one run uses roughly 5,500 of the
10,000 free daily YouTube API units.
Progress goes to state/pipeline/status.json and state/pipeline/run.log; settings to state/pipeline/config.json.
Only one run at a time (state/pipeline/lock.json). A stage that cannot run is skipped with a reason; a
rate limit or bot check stops the analyze stage, never retried.

    python -m niche_lab pipeline [--concept ID ...]
"""

import contextlib
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

STATE = Path("state/pipeline")
DEFAULTS = {
    "concepts": [],  # empty: all 24 curated concepts
    "per_concept": 2,  # videos analyzed per concept (small channels first)
    "max_videos": 10,  # most videos downloaded per run
    "pause_seconds": 20,  # between downloads
    "scout_days": 90,
    "comments_per_concept": 2,  # comment pages (1 unit each) for newcomer-breakout or small-channel videos
    "histories_max": 60,  # upload histories (about 3 units each, refreshed weekly): newcomer and top channels
    "discovery_probes": 4,  # YouTube searches on new candidate topics per run (100 units each)
    "market_languages": ["es", "pt", "de", "fr"],  # other-language markets to probe (ISO codes; up to 6)
    "market_probes": 4,  # niche-language searches per run (100 units each), rotating through every pair
    "clickstream": True,  # Wikipedia reader neighbours, downloaded once a month (about 450 MB, streamed)
    "signals": True,  # Wikipedia readership and Hacker News counts per concept (keyless)
    "youtube_audited_metrics": False,  # ratios (views/subscriber, likes per 1k...): only after YouTube approves an audit
    "reddit": True,  # used only when approved Reddit API keys are in .env
    "transcribe": True,
    "chat_frames": True,  # keep 12 stills per video for a chatbot to describe
    "frames": 12,
    "max_minutes": 20,  # most audio a speech model hears per video
    "rights_basis": "Fair use: temporary research copy, analyzed and deleted (owner's stated basis)",
}
STAGES = ("check", "prune", "scout", "collect", "discover", "markets", "signals", "reddit", "performance", "analyze", "report",
          "ideas", "tasks")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_config(state=STATE):
    saved = _read(Path(state) / "config.json", {}) or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def save_config(changes, state=STATE):
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown settings {sorted(unknown)}; known: {sorted(DEFAULTS)}")
    cfg = {**load_config(state), **changes}
    if not 1 <= int(cfg["per_concept"]) <= 12 or not 1 <= int(cfg["max_videos"]) <= 50:
        raise ValueError("per_concept must be 1-12 and max_videos 1-50")
    if not 0 <= int(cfg["pause_seconds"]) <= 600 or not 1 <= int(cfg["frames"]) <= 30:
        raise ValueError("pause_seconds must be 0-600 and frames 1-30")
    if not 0 <= int(cfg["comments_per_concept"]) <= 5 or not 0 <= int(cfg["histories_max"]) <= 150 \
            or not 0 <= int(cfg["discovery_probes"]) <= 20:
        raise ValueError("comments_per_concept 0-5, histories_max 0-150, discovery_probes 0-20")
    if not 0 <= int(cfg["market_probes"]) <= 12:
        raise ValueError("market_probes must be 0-12")
    from .markets import check_languages
    cfg["market_languages"] = check_languages(cfg["market_languages"])
    if not str(cfg["rights_basis"]).strip():
        raise ValueError("rights_basis cannot be empty")
    _write(Path(state) / "config.json", cfg)
    return cfg


def _alive(pid):
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _stop_api(exc):
    """Quota, rate or key problems end the stage; a single video's refusal does not."""
    text = str(exc)
    return any(x in text for x in ("quota", "Limit", "HTTP 429", "API_KEY", "keyInvalid", "accessNotConfigured",
                                   "SERVICE_DISABLED", "budget exhausted"))


def running(state=STATE):
    """The live run's lock, or None. A lock left by a crashed run is ignored."""
    lock = _read(Path(state) / "lock.json")
    return lock if lock and _alive(int(lock.get("pid", 0))) else None


def status(state=STATE):
    s = _read(Path(state) / "status.json", {}) or {}
    s["running"] = bool(running(state))
    return s


def log_tail(lines=40, state=STATE):
    path = Path(state) / "run.log"
    if not path.is_file():
        return ""
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])


def run(concepts=None, state=STATE, ephemeral="ephemeral", output="output", stages=STAGES, analyze_kwargs=None):
    """Run every stage once. Returns the final status."""
    from . import activity, analyze, chat_review, discovery, gates, ideas, markets, performance, signals, snapshots, tasks
    from .vidstats import calculations
    from .__main__ import main as cli
    from .concepts import concepts as all_concepts
    from .market import Market
    from .sources import YouTube
    from .doctor import check
    from .env import load_env

    state, ephemeral, output = Path(state), str(ephemeral), str(output)  # the CLI parses strings
    state.mkdir(parents=True, exist_ok=True)
    if running(state):
        raise RuntimeError("A pipeline run is already in progress")
    _write(state / "lock.json", {"pid": os.getpid(), "started": _now()})
    load_env()
    cfg = load_config(state)
    only = list(concepts or cfg["concepts"])
    st = {"run_started": _now(), "run_finished": None, "concepts": only or "all",
          "stages": {s: {"state": "pending"} for s in stages}}
    logf = (state / "run.log").open("w", encoding="utf-8")

    def log(msg):
        logf.write(msg.rstrip() + "\n")
        logf.flush()

    def stage(name, fn):
        st["stages"][name] = {"state": "running", "started": _now()}
        _write(state / "status.json", st)
        log(f"== {name} ({_now()})")
        try:
            with contextlib.redirect_stdout(logf), contextlib.redirect_stderr(logf):
                result = fn()
            state_, detail = result if isinstance(result, tuple) else ("done", result)
        except SystemExit as exc:  # argparse errors inside the CLI
            state_, detail = "failed", f"exit {exc.code}"
        except Exception as exc:  # one stage failing must not stop the report or the status file
            log(traceback.format_exc())
            state_, detail = "failed", f"{type(exc).__name__}: {exc}"[:400]
        st["stages"][name].update(state=state_, detail=detail, finished=_now())
        _write(state / "status.json", st)
        log(f"   {state_}: {detail}")
        return state_

    ready = {}

    def do_check():
        result = check(ephemeral=ephemeral)
        ready.update({name: ok for name, ok, _, _ in result["checks"]})
        ready.update({name: ok for name, ok in result["features"]})
        missing = [name for name, ok, _, _ in result["checks"] if not ok and "optional" not in name]
        return "done", ("missing: " + ", ".join(missing)) if missing else "everything required is ready"

    def do_scout():
        if not ready.get("YouTube Data API key"):
            return "skipped", "no YOUTUBE_API_KEY in .env; add a free key to scout YouTube"
        codes = []
        for offset in range(0, len(all_concepts()), 12):
            codes.append(cli(["scout", "--offset", str(offset), "--days", str(cfg["scout_days"]), "--extra", "12",
                              "--out", ephemeral]))
        if all(c != 0 for c in codes):
            return "failed", "no scout pass succeeded (see run.log; often the daily YouTube quota)"
        snap = snapshots.archive(ephemeral)
        return "done", f"{sum(c == 0 for c in codes)}/{len(codes)} scout passes fully succeeded; snapshot {snap.name if snap else 'none'}"

    def do_prune():
        r = snapshots.prune(ephemeral, output=output)
        return "done", f"{len(r['removed'])} expired files removed, {len(r['scrubbed'])} analyses stripped of API fields"

    def do_collect():
        key = os.getenv("YOUTUBE_API_KEY") or os.getenv("YOUTUBE_KEY")
        if not key:
            return "skipped", "no YouTube key"
        goal = gates.load_goal(state.parent / "goal.json")
        seen = snapshots.observations(ephemeral)
        market = Market(key, unit_budget=1200)
        fresh = time.time() - 7 * 86400
        wanted_comments, wanted_channels = [], []
        for c in all_concepts():
            if only and c["id"] not in only:
                continue
            hits = snapshots.newcomer_breakouts(seen, c["id"], goal["newcomer_max_subscribers"],
                                                goal["newcomer_max_channel_age_days"], goal["breakout_views"])
            pool = [h["video"] for h in hits] + [v["video"] for v in seen.values()
                                                 if c["id"] in v["concepts"] and (v.get("channel_subscribers") or 0) < goal["newcomer_max_subscribers"]]
            wanted_comments += list(dict.fromkeys(pool))[: cfg["comments_per_concept"]]
            wanted_channels += [h["channel_id"] for h in hits]
            # Channels of the niche's fastest videos: their upload history shows each hit against the channel's usual.
            mine = [v for v in seen.values() if c["id"] in v["concepts"]]
            fast = sorted(mine, key=lambda v: calculations(v.get("views"), None, None, v.get("published"),
                                                           (v.get("views_over_time") or [[None]])[-1][0])["views_per_day"] or 0,
                          reverse=True)
            wanted_channels += [v["channel_id"] for v in fast[:3]]
        got_c = got_h = 0
        for vid in dict.fromkeys(wanted_comments):
            path = Path(ephemeral) / f"comments-{vid}.json"
            if path.is_file() and path.stat().st_mtime > fresh:
                continue
            try:
                path.write_text(json.dumps(market.comments(vid, 1), ensure_ascii=False), encoding="utf-8")
                got_c += 1
            except Exception as exc:  # comments turned off on one video (plain HTTP 403/404): skip it
                log(f"    comments {vid}: {str(exc)[:120]}")
                if _stop_api(exc):
                    break
        for cid in list(dict.fromkeys(wanted_channels))[: cfg["histories_max"]]:
            path = Path(ephemeral) / f"history-{cid}.json"
            if path.is_file() and path.stat().st_mtime > fresh:
                continue
            try:
                path.write_text(json.dumps(market.channel_history([cid], 1), ensure_ascii=False), encoding="utf-8")
                got_h += 1
            except Exception as exc:
                log(f"    history {cid}: {str(exc)[:120]}")
                if _stop_api(exc):
                    break
        return "done", f"{got_c} comment pages, {got_h} channel histories ({market.units} API units)"

    def do_performance():
        detail = performance.run(ephemeral, cfg["youtube_audited_metrics"])
        return "done", detail + "; " + activity.run(ephemeral, gates.load_goal(state.parent / "goal.json"))

    def do_markets():
        langs, n = cfg["market_languages"], int(cfg["market_probes"])
        if not langs or not n:
            return "skipped", "turned off in settings (market_languages or market_probes)"
        key = os.getenv("YOUTUBE_API_KEY") or os.getenv("YOUTUBE_KEY")
        if not key:
            return "skipped", "no YouTube key"
        queries_path = state.parent / "markets" / "queries.json"
        if not markets.load_queries(queries_path):
            return "skipped", "no other-language searches written yet (chat task translate_queries)"
        last = _read(Path(output) / "gates.json", {}) or {}
        priority = {r["concept"]: r["stage_passed"] for r in last.get("niches", [])}
        return "done", markets.run(ephemeral, YouTube(key, budget=n), langs, n, gates.load_goal(state.parent / "goal.json"),
                                   queries_path, priority, log)

    def do_reddit():
        if not cfg["reddit"]:
            return "skipped", "turned off in settings"
        if not (os.getenv("REDDIT_CLIENT_ID") and os.getenv("REDDIT_CLIENT_SECRET")):
            return "skipped", "no approved Reddit API keys in .env (Reddit requires applying for access)"
        from . import reddit
        try:
            return "done", reddit.run(ephemeral, log=log)
        except reddit.RedditError as exc:
            return "failed", str(exc)

    def do_discover():
        key = os.getenv("YOUTUBE_API_KEY") or os.getenv("YOUTUBE_KEY")
        client = YouTube(key, budget=cfg["discovery_probes"]) if key and cfg["discovery_probes"] else None
        return "done", discovery.run(ephemeral, client, cfg["discovery_probes"], cfg["clickstream"],
                                     gates.load_goal(state.parent / "goal.json"),
                                     log=log, store=state.parent / "discovery")

    def do_analyze():
        if not any(Path(ephemeral).glob("scout*.json")):
            return "skipped", "nothing scouted yet"
        if not ready.get("analyze: download, measure, delete"):
            return "skipped", "FFmpeg, yt-dlp or Deno missing (see check)"
        picks = analyze.from_scout(ephemeral, cfg["per_concept"], only)
        # Stage 2 needs studied competitors: spend the download budget on niches furthest along first.
        last = _read(Path(output) / "gates.json", {}) or {}
        stage = {r["concept"]: r["stage_passed"] for r in last.get("niches", [])}
        picks.sort(key=lambda v: -stage.get(v["concept_id"], 0))
        summary = analyze.run(
            picks, Path(ephemeral) / "analysis", cfg["rights_basis"], cfg["max_videos"], cfg["pause_seconds"],
            log=log, frames=cfg["frames"], do_transcribe=cfg["transcribe"], chat_frames=cfg["chat_frames"],
            max_minutes=cfg["max_minutes"], captions=str(Path(ephemeral) / "transcripts"), **(analyze_kwargs or {}),
        )
        detail = (f"{len(summary['analyzed'])} analyzed, {len(summary['skipped_already_done'])} already done, "
                  f"{len(summary['failed'])} failed")
        stopped = [f for f in summary["failed"] if "stopping" in f["error"]]
        return ("stopped", detail + "; YouTube refused a request, so the run stopped early") if stopped else ("done", detail)

    def do_report():
        args = ["research", "--subjects", "0", "--out", output]
        args += [x for c in only for x in ("--concept", c)] or ["--concepts"]
        if any(Path(ephemeral).glob("scout*.json")):
            args += ["--collected", ephemeral]
        reviews = chat_review.merge(output) or Path(output) / "reviews.csv"
        if Path(reviews).is_file():
            args += ["--reviews", str(reviews)]
        code = cli(args)
        return ("done" if code == 0 else "failed"), f"report at {Path(output) / 'report.html'}"

    lab = tasks.Lab(ephemeral, output, state.parent)  # state/ holds goal, pilots, reviews, labels, briefs, findings

    def do_signals():
        if not cfg["signals"]:
            return "skipped", "turned off in settings"
        return "done", signals.collect(output, state.parent / "discovery")

    def do_ideas():
        result = lab.rebuild()
        counts = {n: sum(r["stage_passed"] == n for r in result["niches"]) for n in range(4)}
        planned = sum(ideas.load_brief(r["id"], lab.briefs) is not None for r in result["niches"])
        return "done", (f"stages passed: {counts[3]} at 3/3, {counts[2]} at 2/3, {counts[1]} at 1/3, {counts[0]} at 0/3; "
                        f"{planned} ideas with a written plan; evidence {result['evidence']['snapshots']} snapshots "
                        f"over {result['evidence']['span_days']} days; dossiers in {Path(output) / 'ideas'}")

    def do_tasks():
        open_ = tasks.queue(lab)
        kinds = {}
        for tid, _ in open_:
            kinds[tid.split(":")[0]] = kinds.get(tid.split(":")[0], 0) + 1
        return "done", f"{len(open_)} chat tasks waiting " + json.dumps(kinds)

    fns = {"check": do_check, "prune": do_prune, "scout": do_scout, "collect": do_collect, "discover": do_discover, "markets": do_markets,
           "signals": do_signals, "reddit": do_reddit, "performance": do_performance, "analyze": do_analyze, "report": do_report, "ideas": do_ideas, "tasks": do_tasks}
    try:
        for name in stages:
            stage(name, fns[name])
    finally:
        st["run_finished"] = _now()
        _write(state / "status.json", st)
        logf.close()
        with contextlib.suppress(OSError):
            (state / "lock.json").unlink()
    return st


def main(argv=None):
    import argparse

    p = argparse.ArgumentParser(prog="python -m niche_lab pipeline", description=__doc__.split("\n\n")[0])
    p.add_argument("--concept", action="append", default=[], help="Only this concept (repeatable)")
    a = p.parse_args(argv)
    t = time.monotonic()
    try:
        st = run(a.concept)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    for name, s in st["stages"].items():
        print(f"{name:8} {s['state']:8} {s.get('detail', '')}")
    print(f"finished in {time.monotonic() - t:.0f}s; details: {STATE / 'run.log'}")
    return 0 if all(s["state"] in ("done", "skipped") for s in st["stages"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
