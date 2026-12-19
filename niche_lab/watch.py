"""Watch sheet: review scouted videos in YouTube's own embedded player and record structured notes.

This is how the lab gets at what a video actually looks and sounds like without downloading it:
a person watches through the official player and writes down what they see and hear. Notes are
saved as watch-notes.csv next to the sheet, which `research --collected` attaches to reviews.

Embedded players refuse to load from file:// pages, so use --serve: it serves the folder on
127.0.0.1 only, and its "Save to lab" button writes watch-notes.csv straight into that folder.
"""

import json
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .html_report import esc, page
from .scout import subscribers

NOTE_FIELDS = [
    ("hook", "Hook, first 30 seconds: what does it promise?", None),
    ("visuals", "Visuals: what is on screen (stock, animation, simulation, live action, screen recording, AI imagery)?", None),
    ("audio", "Audio: narration (human or AI voice), music, sound design, audio quality", None),
    ("structure", "Structure and pacing", None),
    ("effort", "Production effort", ("", "low", "medium", "high")),
    ("quality", "Overall quality, 0 to 5", ("", "0", "1", "2", "3", "4", "5")),
    ("weakness", "Weakest part, and what an original version could do better", None),
    ("audience", "Audience reaction worth noting (comments, likes)", None),
]
META_FIELDS = ["concept_id", "video_id", "video_url", "title", "channel", "channel_subscribers", "views", "published"]
CSV_FIELDS = META_FIELDS + ["watched_on"] + [k for k, _, _ in NOTE_FIELDS]
MAX_NOTES_BYTES = 2_000_000

EXTRA_CSS = """
.video{display:grid;grid-template-columns:minmax(280px,480px) 1fr;gap:16px;border:1px solid var(--line);border-radius:10px;padding:14px;margin:14px 0;background:var(--card)}
@media (max-width:820px){.video{grid-template-columns:1fr}}
.player{position:relative;aspect-ratio:16/9;background:#000;border-radius:8px;overflow:hidden}
.player img,.player iframe{width:100%;height:100%;object-fit:cover;border:0;display:block}
.player button{position:absolute;inset:auto 12px 12px auto;font:inherit;padding:6px 12px;border-radius:6px;border:0;background:var(--accent);color:#fff;cursor:pointer}
.notes label{display:block;font-size:13px;color:var(--muted);margin-top:8px}
.notes textarea,.notes select{width:100%;font:inherit;padding:6px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.notes textarea{min-height:44px;resize:vertical}
.toolbar{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;flex-wrap:wrap;z-index:2}
.toolbar button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
"""

SCRIPT = """
const FIELDS = %s, KEY = "nichelab-watch:";
const cards = [...document.querySelectorAll(".video")];
function load(card){const v=JSON.parse(localStorage.getItem(KEY+card.dataset.concept_id+":"+card.dataset.video_id)||"{}");
  card.querySelectorAll("[data-field]").forEach(el=>{el.value=v[el.dataset.field]||""});}
function save(card){const v={};card.querySelectorAll("[data-field]").forEach(el=>{if(el.value.trim())v[el.dataset.field]=el.value});
  if(Object.keys(v).length)v.watched_on=v.watched_on||new Date().toISOString().slice(0,10);
  localStorage.setItem(KEY+card.dataset.concept_id+":"+card.dataset.video_id,JSON.stringify(v));count();}
function count(){document.getElementById("done").textContent=cards.filter(c=>Object.keys(JSON.parse(localStorage.getItem(KEY+c.dataset.concept_id+":"+c.dataset.video_id)||"{}")).length).length;}
cards.forEach(card=>{load(card);card.addEventListener("input",()=>save(card));
  card.querySelector(".player button").addEventListener("click",ev=>{const f=document.createElement("iframe");
    f.src="https://www.youtube-nocookie.com/embed/"+encodeURIComponent(card.dataset.video_id);f.title=card.dataset.title;
    f.allow="encrypted-media; picture-in-picture; fullscreen";f.referrerPolicy="strict-origin-when-cross-origin";
    const p=card.querySelector(".player");p.replaceChildren(f);});});
function q(s){s=String(s??"");return /[",\\r\\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;}
function csv(){const rows=[FIELDS.join(",")];
  cards.forEach(c=>{const v=JSON.parse(localStorage.getItem(KEY+c.dataset.concept_id+":"+c.dataset.video_id)||"{}");
    if(!Object.keys(v).length)return;rows.push(FIELDS.map(f=>q(f in c.dataset?c.dataset[f]:v[f])).join(","));});
  return rows.join("\\r\\n")+"\\r\\n";}
document.getElementById("download").addEventListener("click",()=>{const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([csv()],{type:"text/csv"}));a.download="watch-notes.csv";a.click();});
const saveBtn=document.getElementById("savelab"),status=document.getElementById("status");
if(location.protocol.startsWith("http")){saveBtn.hidden=false;
  saveBtn.addEventListener("click",async()=>{try{const r=await fetch("save-notes",{method:"POST",headers:{"Content-Type":"text/csv"},body:csv()});
    status.textContent=r.ok?"Saved watch-notes.csv to the lab folder":"Save failed: HTTP "+r.status;}catch(e){status.textContent="Save failed: "+e;}});}
else{status.textContent="Opened as a file: players will not load. Run: python -m niche_lab watch --serve";}
count();
"""


def _scout_reports(source):
    source = Path(source)
    paths = sorted(source.glob("scout*.json")) if source.is_dir() else [source]
    if not paths:
        raise ValueError(f"No scout*.json in {source}; run: python -m niche_lab scout")
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def shortlist(reports, per_concept=4, only=()):
    """Per concept, interleave small-channel and other videos (small first), deduplicated, in API order."""
    result = []
    small_max = 10_000
    for report in reports:
        small_max = report.get("small_max_subscribers", small_max)
        for row in report.get("concepts", []):
            c = row.get("concept", {})
            if only and c.get("id") not in only:
                continue
            small, other, seen = [], [], set()
            for entry in row.get("youtube", []):
                if entry.get("status") != "ok":
                    continue
                for v in entry.get("videos", []):
                    if v.get("id") in seen:
                        continue
                    seen.add(v.get("id"))
                    sn = v.get("snippet", {})
                    subs = subscribers(entry.get("channels", {}).get(sn.get("channelId")))
                    item = {
                        "concept_id": c.get("id"),
                        "video_id": v.get("id"),
                        "video_url": "https://www.youtube.com/watch?v=" + v.get("id", ""),
                        "title": sn.get("title") or "",
                        "channel": sn.get("channelTitle") or "",
                        "channel_subscribers": "" if subs is None else str(subs),
                        "views": v.get("statistics", {}).get("viewCount", ""),
                        "published": (sn.get("publishedAt") or "")[:10],
                        "small": subs is not None and subs < small_max,
                        "query": entry.get("query"),
                    }
                    (small if item["small"] else other).append(item)
            picks = []
            while len(picks) < per_concept and (small or other):
                for pool in (small, other):
                    if pool and len(picks) < per_concept:
                        picks.append(pool.pop(0))
            if picks:
                result.append({"concept": c, "videos": picks})
    return result


def write_sheet(groups, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for g in groups:
        c = g["concept"]
        cards = []
        for v in g["videos"]:
            data = " ".join(f'data-{k}="{esc(v[k])}"' for k in META_FIELDS)
            fields = []
            for key, label, options in NOTE_FIELDS:
                control = (
                    f'<select data-field="{key}">' + "".join(f"<option>{esc(o)}</option>" for o in options) + "</select>"
                    if options
                    else f'<textarea data-field="{key}"></textarea>'
                )
                fields.append(f"<label>{esc(label)}{control}</label>")
            subs = v["channel_subscribers"]
            facts = " · ".join(
                x
                for x in (
                    esc(v["channel"]),
                    f"{int(subs):,} subscribers" if subs else "subscribers hidden",
                    f"{int(v['views']):,} views" if str(v["views"]).isdigit() else "",
                    esc(v["published"]),
                )
                if x
            )
            cards.append(
                f'<div class="video" {data}><div><div class="player">'
                f'<img loading="lazy" alt="" src="https://i.ytimg.com/vi/{esc(v["video_id"])}/hqdefault.jpg">'
                "<button>Play here</button></div>"
                f'<p><b>{esc(v["title"])}</b>'
                + (' <span class="badge ok">small channel</span>' if v["small"] else "")
                + f'<br><span class="muted">{facts}</span><br>'
                f'<a href="{esc(v["video_url"])}" rel="noreferrer" target="_blank">Open on YouTube</a>'
                f' <span class="muted">· found by “{esc(v["query"])}”</span></p></div>'
                f'<div class="notes">{"".join(fields)}</div></div>'
            )
        blocks.append(
            f'<h2>{esc(c.get("name"))}</h2><p class="muted">{esc(c.get("premise"))}</p>' + "".join(cards)
        )
    total = sum(len(g["videos"]) for g in groups)
    body = (
        "<h1>Watch sheet</h1>"
        '<p class="muted">Watch in YouTube\'s own player and note what you see and hear. Small channels come first in each '
        "group so you also see what typical uploads look like, not only the winners. Notes are kept in this browser "
        "until you save them. Nothing is downloaded.</p>"
        f'<div class="toolbar"><span><b id="done">0</b> of {total} videos noted</span>'
        '<button id="savelab" hidden>Save to lab</button><button id="download">Download CSV</button>'
        '<span id="status" class="muted"></span></div>' + "".join(blocks)
    )
    html = page("Watch sheet", body, SCRIPT % json.dumps(CSV_FIELDS))
    path.write_text(html.replace("</style>", EXTRA_CSS + "</style>", 1), encoding="utf-8")
    return total


class Handler(SimpleHTTPRequestHandler):
    """Static files plus one endpoint that saves watch notes next to the sheet. Bound to 127.0.0.1 only."""

    def do_POST(self):
        port = self.server.server_address[1]
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_NOTES_BYTES:
            self.close_connection = True
            self.send_error(413)
            return
        # Read the bounded body before any reply, so a rejected client sees the status, not a reset connection.
        raw = self.rfile.read(length)
        # Only this page may save: a fixed loopback Host blocks DNS rebinding, a matching Origin blocks other sites.
        if (
            self.path != "/save-notes"
            or host not in (f"127.0.0.1:{port}", f"localhost:{port}")
            or (origin and origin != "http://" + host)
        ):
            self.send_error(403)
            return
        text = raw.decode("utf-8", errors="replace")
        if not text.startswith(",".join(CSV_FIELDS)):
            self.send_error(400)
            return
        (Path(self.directory) / "watch-notes.csv").write_text(text, encoding="utf-8", newline="")
        self.send_response(204)
        self.end_headers()

    def end_headers(self):
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # The stdlib default (reuse on) lets Windows bind a port another program is already listening on,
    # so requests would silently go to that program. Refuse busy ports instead.
    allow_reuse_address = False


def serve(path, port=8765, open_browser=True):
    path = Path(path).resolve()
    handler = partial(Handler, directory=str(path.parent))
    try:
        server = Server(("127.0.0.1", port), handler)
    except OSError:
        server = Server(("127.0.0.1", 0), handler)
        print(f"Port {port} is in use; using {server.server_port} instead.", flush=True)
    url = f"http://127.0.0.1:{server.server_port}/{path.name}"
    print(f"Watch sheet at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
