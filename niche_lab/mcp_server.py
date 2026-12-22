"""Chatbot connector (Model Context Protocol, stdio): run the whole lab from any MCP chat app.

Works with apps that start local MCP servers: Claude Desktop, Claude Code, Cursor, VS Code, LM Studio,
Gemini CLI and others. The chat starts runs, watches progress, describes the stills the analyzer kept
(free: the chat app does the looking), reviews niches, reads the report and sets a schedule. Keys stay in
.env and are never returned to the chat.

    python -m niche_lab mcp        (chat apps start this themselves; see README "Chatbot connector")
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)  # chat apps start servers from anywhere; every lab path is relative to the repo

from mcp.server.mcpserver import Image, MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from . import analyze, chat_review, discovery, gates, pipeline, snapshots, tasks, trends  # noqa: E402
from .calibrate import load_analytics  # noqa: E402
from .concepts import concepts as all_concepts  # noqa: E402
from .env import load_env  # noqa: E402

EPHEMERAL, OUTPUT = Path("ephemeral"), Path("output")
ANALYSIS = EPHEMERAL / "analysis"
TASK = "NicheLab pipeline"

INSTRUCTIONS = """YouTube Niche Lab turns weeks of collected evidence into working YouTube niche ideas: one dossier
per niche (evidence plus a complete plan), judged in three stages against a goal the user set in advance:
desk evidence, competitor study, then the user's own pilots. Never claim a niche will succeed before stage 3.

To work the lab, loop:  next_task -> do it -> submit_task  until no tasks are left. Tasks come most valuable
first: describe competitor videos from their stills (you cannot hear audio; use the measurements and transcript),
confirm which newcomer breakouts are on topic, promote or decline discovered topics, compare thumbnails of the
best videos with the rest, advocate and SCEPTIC reviews
(research with your own web tools; cite URLs), and write each idea's plan. Tell the user briefly what you did.

Other tools: lab_status (start here), start_pipeline / pipeline_progress (a run takes minutes; check at most once a
minute), niche_report / niche_detail, show_goal / set_goal, schedule_pipeline (daily recommended),
open_keys_file (keys never go through the chat), trends_links / import_trends (is YouTube search interest rising?
the user clicks a link and the download button, you import the CSV), and for pilots record_prediction (before publishing), add_pilot,
import_pilot_analytics (YouTube Studio > Analytics > Advanced mode > Export CSV). Never ask the user to type commands."""

mcp = MCPServer("niche-lab", instructions=INSTRUCTIONS)
_register = mcp.tool


def _tool():
    """Register a tool whose ValueError/OSError messages reach the chat, so it can correct its input."""
    import functools

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (ValueError, OSError, RuntimeError) as exc:
                raise ToolError(str(exc)) from exc
        return _register()(inner)
    return wrap


mcp.tool = _tool


def _python():
    venv = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return str(venv if venv.is_file() else sys.executable)


@mcp.tool()
def lab_status() -> str:
    """Setup readiness, the last pipeline run, stills waiting for description, and the schedule."""
    from .doctor import check

    load_env()
    result = check()
    lines = ["Setup:"]
    lines += [f"  [{'OK' if ok else '--'}] {name}: {good if ok else fix}" for name, ok, good, fix in result["checks"]]
    lines += ["Features:"] + [f"  [{'OK' if ok else '--'}] {name}" for name, ok in result["features"]]
    lines += [f"Note: {n}" for n in result["notes"]]
    st = pipeline.status()
    if st.get("run_started"):
        lines.append(f"Last run started {st['run_started']}" + (" (still running)" if st["running"] else
                                                                   f", finished {st.get('run_finished')}"))
        lines += [f"  {k}: {v.get('state')} {v.get('detail', '')}" for k, v in st.get("stages", {}).items()]
    else:
        lines.append("No pipeline run yet.")
    open_ = tasks.queue(LAB)
    lines.append(f"Chat tasks waiting: {len(open_)}" + (f" (next: {open_[0][1]})" if open_ else ""))
    cov = snapshots.coverage(EPHEMERAL)
    lines.append(f"Evidence so far: {cov['snapshots']} snapshots ({cov['first'] or '-'} to {cov['last'] or '-'}), "
                 f"{cov['videos_seen']} videos, {cov['channels_seen']} channels")
    g = OUTPUT / "gates.json"
    if g.is_file():
        res = json.loads(g.read_text(encoding="utf-8"))
        best = res["niches"][:3]
        lines.append("Furthest niches: " + "; ".join(f"{r['name']} {r['stage_passed']}/3" for r in best))
    lines.append("Report: " + (str((OUTPUT / 'report.html').resolve()) if (OUTPUT / "report.json").is_file() else "none yet"))
    have = {s["concept"] for s in trends.load(LAB.trends)["series"] if s["property"] == "youtube"}
    lines.append(f"YouTube search trends imported: {len(have)} of {len(all_concepts())} niches"
                 + ("" if len(have) >= len(all_concepts()) else " (trends_links gives the user links to download)"))
    lines.append("Schedule: " + _schedule_text())
    lines.append("Settings: " + json.dumps(pipeline.load_config()))
    return "\n".join(lines)


@mcp.tool()
def list_concepts() -> list[dict]:
    """The 24 curated channel concepts (id, name, premise, pilot) the pipeline researches."""
    return [{k: c[k] for k in ("id", "name", "premise", "pilot")} for c in all_concepts()]


@mcp.tool()
def update_settings(changes: dict) -> dict:
    """Change pipeline settings and return them all. Keys: concepts (list of concept ids, empty = all),
    per_concept, max_videos, pause_seconds, scout_days, comments_per_concept, histories_max, discovery_probes,
    market_languages (up to 6 ISO codes such as es, pt, de, fr, hi, ja), market_probes (other-language searches per
    run, 100 units each), clickstream, transcribe, chat_frames, frames, max_minutes, rights_basis (the user's basis for temporary
    downloads, recorded with every result)."""
    return pipeline.save_config(changes)


@mcp.tool()
def start_pipeline(concepts: list[str] | None = None) -> str:
    """Start one full run in the background (minutes to an hour). Optionally limit it to concept ids."""
    if pipeline.running():
        return "A run is already in progress; use pipeline_progress."
    known = {c["id"] for c in all_concepts()}
    bad = sorted(set(concepts or []) - known)
    if bad:
        return f"Unknown concept ids {bad}; see list_concepts."
    args = [_python(), "-m", "niche_lab", "pipeline", *[x for c in concepts or [] for x in ("--concept", c)]]
    flags = 0x00000008 | 0x00000200 | 0x08000000 if sys.platform == "win32" else 0  # detached, own group, no window
    subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, start_new_session=sys.platform != "win32",
                     env={**os.environ, "HF_HUB_DISABLE_SYMLINKS_WARNING": "1"})
    return "Started. Check pipeline_progress in a minute or two."


@mcp.tool()
def pipeline_progress(log_lines: int = 30) -> str:
    """Stage states of the current or last run, plus the end of its log."""
    st = pipeline.status()
    if not st.get("run_started"):
        return "No run yet."
    head = [f"{'Running' if st['running'] else 'Finished'}; started {st['run_started']}"]
    head += [f"{k}: {v.get('state')} {v.get('detail', '')}" for k, v in st.get("stages", {}).items()]
    return "\n".join(head) + "\n--- log ---\n" + pipeline.log_tail(max(5, min(log_lines, 200)))


@mcp.tool()
def niche_report(top: int = 10) -> str:
    """The latest ranked report: niches with scores, reviewed dimensions and collected evidence counts."""
    g = OUTPUT / "gates.json"
    if g.is_file():
        res = json.loads(g.read_text(encoding="utf-8"))
        ev = res["evidence"]
        lines = [f"Gates as of {res['as_of'][:16]}. Goal: {res['goal']['success']}",
                 f"Evidence: {ev['snapshots']} snapshots over {ev['span_days']} days, {ev['videos_seen']} videos, "
                 f"{ev['channels_seen']} channels"]
        for r in res["niches"][: max(1, min(top, 100))]:
            lines.append(f"- {r['id']} ({r['name']}{', discovered' if r['origin'] != 'curated' else ''}): "
                         f"{r['stage_passed']}/3. {r['verdict']} Next: {r['next']}")
        lines.append(f"Dossiers: {(OUTPUT / 'ideas' / 'README.md').resolve()}. Open chat tasks: {len(tasks.queue(LAB))}")
        return "\n".join(lines)
    path = OUTPUT / "report.json"
    if not path.is_file():
        return "No report yet; run start_pipeline."
    from .evidence import summarize

    report = json.loads(path.read_text(encoding="utf-8"))
    lines = [f"Report as of {report['as_of']} ({(OUTPUT / 'report.html').resolve()})"]
    for r in report["niches"][: max(1, min(top, 100))]:
        score = "unreviewed" if r.get("opportunity_score") is None else f"score {r['opportunity_score']}"
        lines.append(f"- {r['id']}: {r['subject']} [{score}, {r.get('dimensions_reviewed', 0)} dims reviewed]"
                     + (f" | collected: {summarize(r['collected'])}" if r.get("collected") else ""))
    return "\n".join(lines)


def _rebuild_report():
    merged = chat_review.merge(OUTPUT)
    args = [_python(), "-m", "niche_lab", "research", "--subjects", "0", "--out", str(OUTPUT),
            "--reviews", str(merged or OUTPUT / "reviews.csv")]
    cfg = pipeline.load_config()
    args += [x for c in cfg["concepts"] for x in ("--concept", c)] or ["--concepts"]
    if any(EPHEMERAL.glob("scout*.json")):
        args += ["--collected", str(EPHEMERAL)]
    subprocess.run(args, cwd=ROOT, capture_output=True, timeout=300)
    LAB.rebuild()


LAB = tasks.Lab(EPHEMERAL, OUTPUT, Path("state"))


@mcp.tool()
def next_task() -> list:
    """The most valuable open task, with everything needed to do it (stills come as images). Do it, then call
    submit_task with its id. Loop until none are left."""
    open_ = tasks.queue(LAB)
    if not open_:
        return ["No tasks waiting. Either start_pipeline to collect more evidence, or the lab is up to date."]
    text, images = tasks.describe(LAB, open_[0][0])
    head = f"{len(open_)} tasks open; this one: {open_[0][1]}.\n"
    return [head + text] + [x for i, img in enumerate(images) for x in (
        f"Image {i + 1}", Image(path=img) if isinstance(img, Path) else Image(data=img, format="jpeg"))]


@mcp.tool()
def submit_task(task_id: str, result: dict) -> str:
    """Save a task's result (the fields its instructions list). Gates and idea dossiers are rebuilt."""
    msg = tasks.submit(LAB, task_id, result)
    if task_id.startswith("review:"):
        _rebuild_report()
    return msg


@mcp.tool()
def niche_detail(hypothesis_id: str) -> str:
    """Every gate check for one niche, its newcomer breakouts (raw public records) and how it moved over time."""
    g = OUTPUT / "gates.json"
    if not g.is_file():
        return "No gates yet; run start_pipeline."
    r = next((r for r in json.loads(g.read_text(encoding="utf-8"))["niches"] if r["id"] == hypothesis_id), None)
    if not r:
        return f"Unknown niche {hypothesis_id}; see niche_report."
    lines = [f"{r['name']} ({r['id']}): {r['stage_passed']}/3. {r['verdict']}"]
    for s in ("stage1", "stage2", "stage3"):
        lines.append(s.replace("stage", "Stage ") + ":")
        lines += [f"  [{'OK' if x['ok'] else '--'}] {x['check']}: {x['detail']}" for x in r[s]]
    lines.append("Scores used (lower of advocate and sceptic): " + json.dumps(r["score_used"]))
    lines.append("Newcomer breakouts: " + (json.dumps(r["newcomer_breakouts"], ensure_ascii=False) if r["newcomer_breakouts"] else "none seen yet"))
    t = gates.trend(hypothesis_id)
    if t:
        lines.append("Over time: " + ", ".join(f"{x['date']} {x['stage_passed']}/3" for x in t[-12:]))
    return "\n".join(lines)


@mcp.tool()
def show_goal() -> dict:
    """The success definition and the stage targets every niche is judged against."""
    return gates.load_goal()


@mcp.tool()
def set_goal(changes: dict) -> dict:
    """Change the success definition or targets (fields as in show_goal). Set these BEFORE looking at
    results, and after pilots report, so the bar is not moved to fit a favourite niche."""
    result = gates.save_goal(changes)
    _rebuild_report()
    return result


@mcp.tool()
def discovery_candidates(top: int = 15) -> dict:
    """Niche ideas found from data: probed topics with newcomer breakouts, viewer comment requests, and the
    Wikipedia articles readers of each subject open next."""
    return discovery.candidates(EPHEMERAL, max(1, min(top, 50)))


@mcp.tool()
def trends_links(niches: list[str] | None = None, one_per_link: bool = False) -> list[dict]:
    """Google Trends links (YouTube Search, five years) for the user to open, five niches each; default: niches
    without a YouTube trend yet. On each page the user clicks the download button on "Interest over time", then you
    call import_trends. Use one_per_link for niches reported as "too little interest" beside bigger terms."""
    return trends.links(niches, LAB.trends, one_per_link)


@mcp.tool()
def import_trends(youtube_search: bool, csv_paths: list[str] | None = None, matches: dict | None = None) -> str:
    """Import Google Trends "Interest over time" CSVs. Without csv_paths it takes the Trends files that arrived in the
    user's Downloads folder in the last two days. youtube_search: true only if the page's filter said YouTube Search
    (trends_links sets it; the file itself doesn't say, so ask if unsure). matches: {term in the file: niche id}
    for terms the lab doesn't recognise."""
    paths = csv_paths or trends.recent_downloads()
    if not paths:
        return "No Trends CSV from the last two days in Downloads. Ask the user for the file's full path."
    r = trends.import_files(paths, youtube_search, matches, LAB.trends)
    if r["stored"]:
        LAB.rebuild()
    lines = [f"Read {len(paths)} files, stored {len(r['stored'])} trends."]
    lines += [f"- {s['concept']}: {trends.sentence(s)}" for s in r["stored"]]
    if r["unmatched"]:
        lines.append("Not matched to a niche (call again with matches): " + ", ".join(r["unmatched"]))
    return "\n".join(lines + [f"Could not read {e}" for e in r["errors"]])


@mcp.tool()
def record_prediction(hypothesis_id: str, label: str, views_28d: int, ctr_percent: float,
                      avg_percent_viewed: float, reasoning: str = "") -> str:
    """Before a pilot is published: forecast its first 28 days. Stage 3 only counts pilots forecast in advance,
    and comparing forecasts with results shows how far to trust the reviews."""
    gates.record_prediction(hypothesis_id, label, views_28d, ctr_percent, avg_percent_viewed, reasoning)
    return "Prediction recorded."


@mcp.tool()
def add_pilot(video_id: str, hypothesis_id: str, published: str) -> str:
    """Register one of the user's own published pilot videos (published as YYYY-MM-DD)."""
    rows = gates.add_pilot(video_id, hypothesis_id, published)
    return f"{len(rows)} pilots registered."


@mcp.tool()
def import_pilot_analytics(csv_path: str) -> str:
    """Import a YouTube Studio export (Analytics > Advanced mode > Export > CSV, 'Table data.csv') for the
    user's channel; the gates use the newest one. Give the file's full path."""
    src = Path(csv_path).expanduser()
    rows = load_analytics(src)
    dest = gates.PILOTS / "analytics" / f"studio-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    known = {p["video_id"] for p in gates.pilots()}
    _rebuild_report()
    return f"Imported {len(rows)} videos ({len(known & set(rows))} are registered pilots). Gates rebuilt."


@mcp.tool()
def schedule_pipeline(frequency: str = "weekly", time: str = "09:00", day: str = "MON") -> str:
    """Repeat the pipeline on this computer (Windows Task Scheduler): frequency daily, weekly or off;
    time HH:MM (24 h, local); day MON-SUN for weekly. Runs while the user is signed in."""
    if sys.platform != "win32":
        return "Scheduling is built for Windows; on other systems add a cron entry for: python -m niche_lab pipeline"
    if frequency == "off":
        r = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
        return "Schedule removed." if r.returncode == 0 else "No schedule to remove."
    if frequency not in ("daily", "weekly"):
        return "frequency must be daily, weekly or off"
    script = ROOT / "state" / "run-pipeline.cmd"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(f'@echo off\r\ncd /d "{ROOT}"\r\nset HF_HUB_DISABLE_SYMLINKS_WARNING=1\r\n'
                      f'"{_python()}" -m niche_lab pipeline\r\n', encoding="utf-8")
    cmd = ["schtasks", "/Create", "/F", "/TN", TASK, "/TR", f'"{script}"', "/ST", time,
           "/SC", "DAILY" if frequency == "daily" else "WEEKLY"]
    if frequency == "weekly":
        cmd += ["/D", day.upper()[:3]]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return "Could not create the schedule: " + (r.stderr or r.stdout).strip()
    return f"Scheduled {frequency} at {time}" + (f" on {day.upper()[:3]}" if frequency == "weekly" else "") + \
        ". Results wait for the next chat (lab_status)."


def _schedule_text():
    if sys.platform != "win32":
        return "not available here"
    r = subprocess.run(["schtasks", "/Query", "/TN", TASK, "/FO", "LIST"], capture_output=True, text=True)
    if r.returncode != 0:
        return "none"
    keep = [line.strip() for line in r.stdout.splitlines() if line.split(":")[0].strip() in ("Next Run Time", "Status")]
    return "; ".join(keep) or "set"


@mcp.tool()
def open_keys_file() -> str:
    """Open the lab's .env file in Notepad so the user can paste free keys (YouTube, Groq, Cloudflare).
    Never ask the user to paste keys into the chat."""
    from .doctor import check

    check(init=True)
    path = ROOT / ".env"
    if sys.platform == "win32":
        subprocess.Popen(["notepad.exe", str(path)])
        return f"Opened {path} in Notepad. Save it, then call lab_status to confirm the keys are detected."
    return f"Edit {path} and fill in the keys, then call lab_status."


def main():
    load_env()
    mcp.run()


if __name__ == "__main__":
    main()
