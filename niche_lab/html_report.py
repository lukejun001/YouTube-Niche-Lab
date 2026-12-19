"""Self-contained HTML reports (no external assets). All data is escaped."""

import html
import json

from .evidence import summarize
from .rank import FIELDS

CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--muted:#6b6b70;--line:#e3e3e8;--head:#f4f4f7;--accent:#2563eb;--ok:#15803d;--warn:#b45309;--card:#fafafc}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececf0;--muted:#a0a0a8;--line:#2c2c31;--head:#1d1d21;--accent:#7aa2ff;--ok:#4ade80;--warn:#fbbf24;--card:#1a1a1e}}
*{box-sizing:border-box}
body{font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0 auto;padding:24px;max-width:1300px;background:var(--bg);color:var(--fg)}
h1{margin:0 0 4px}h2{margin-top:32px}
.muted{color:var(--muted)}
a{color:var(--accent)}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;min-width:150px}
.card b{display:block;font-size:24px}
.controls{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}
.controls input,.controls select{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.table-wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%}
td,th{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:var(--head);position:sticky;top:0;white-space:nowrap}
th[data-sort]{cursor:pointer}th[data-sort]:after{content:" \\2195";color:var(--muted)}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;border:1px solid var(--line);white-space:nowrap}
.badge.ok{color:var(--ok);border-color:var(--ok)}.badge.warn{color:var(--warn);border-color:var(--warn)}
.bar{height:6px;background:var(--line);border-radius:3px;margin-top:4px;min-width:60px}
.bar span{display:block;height:100%;background:var(--accent);border-radius:3px}
details summary{cursor:pointer;color:var(--accent)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--card);padding:10px;border-radius:8px;border:1px solid var(--line)}
"""

SORT_FILTER_JS = """
document.querySelectorAll("table[data-sortable]").forEach(t=>{
  t.querySelectorAll("th[data-sort]").forEach((th,i)=>{
    let asc=th.dataset.sort==="num";  // first click: numbers high-to-low, text A-Z
    th.addEventListener("click",()=>{
      asc=!asc;const rows=[...t.tBodies[0].rows];const idx=th.cellIndex;const num=th.dataset.sort==="num";
      rows.sort((a,b)=>{let x=a.cells[idx].dataset.v??a.cells[idx].textContent,y=b.cells[idx].dataset.v??b.cells[idx].textContent;
        if(num){x=x===""?-Infinity:+x;y=y===""?-Infinity:+y;return asc?x-y:y-x}
        return asc?x.localeCompare(y):y.localeCompare(x)});
      rows.forEach(r=>t.tBodies[0].appendChild(r));
    });
  });
});
const q=document.getElementById("q"),fs=document.getElementById("fsubject"),ff=document.getElementById("fformat"),fr=document.getElementById("freviewed");
function applyFilter(){const text=q.value.toLowerCase();let shown=0;
  document.querySelectorAll("#niches tbody tr").forEach(r=>{
    const ok=(!text||r.textContent.toLowerCase().includes(text))&&(!fs.value||r.dataset.subject===fs.value)&&(!ff.value||r.dataset.format===ff.value)&&(!fr.checked||r.dataset.reviewed!=="0");
    r.hidden=!ok;if(ok)shown++});
  document.getElementById("shown").textContent=shown;}
[q,fs,ff,fr].forEach(el=>el&&el.addEventListener("input",applyFilter));
"""


def esc(value):
    return html.escape(str(value if value is not None else "Unknown"), quote=True)


def page(title, body, script=""):
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(title)}</title><style>{CSS}</style><body>{body}"
        + (f"<script>{script}</script>" if script else "")
        + "</body></html>"
    )


def _num_cell(value, fmt="{:,.0f}"):
    if value is None:
        return '<td class="num muted" data-v="">Unknown</td>'
    return f'<td class="num" data-v="{esc(value)}">{esc(fmt.format(value))}</td>'


def _status_badge(row):
    if row.get("opportunity_score") is not None:
        cls = "ok"
    elif row.get("dimensions_reviewed"):
        cls = "warn"
    else:
        cls = ""
    return f'<span class="badge {cls}">{esc(row["status"])}</span>'


def write_report(report, path):
    niches = report["niches"]
    subjects = report.get("subject_screen", [])
    reviewed = sum(r.get("opportunity_score") is not None for r in niches)
    partial = sum(bool(r.get("dimensions_reviewed")) and r.get("opportunity_score") is None for r in niches)

    cards = "".join(
        f'<div class="card"><span class="muted">{esc(label)}</span><b>{esc(value)}</b></div>'
        for label, value in (
            ("Subjects", len(subjects)),
            ("Hypotheses", len(niches)),
            ("Fully reviewed", reviewed),
            ("Partly reviewed", partial),
            ("Source errors", sum(len(v) for v in report.get("errors", {}).values())),
        )
    )

    subject_rows = []
    for s in subjects:
        momentum = s.get("momentum")
        subject_rows.append(
            "<tr>"
            + (
                f'<td><a href="{esc(s["wiki_url"])}">{esc(s["subject"])}</a></td>'
                if s.get("wiki_url")
                else f"<td>{esc(s['subject'])}</td>"
            )
            + _num_cell(s.get("recent_daily"))
            + _num_cell(s.get("prior_daily"))
            + _num_cell(None if momentum is None else momentum * 100, "{:+.1f}%")
            + _num_cell(s.get("hn_recent_stories"))
            + f"<td>{esc(s['status'])}</td></tr>"
        )

    niche_rows = []
    for r in niches:
        links = " · ".join(f'<a href="{esc(url)}" rel="noreferrer">{esc(name)}</a>' for name, url in r["links"].items())
        score = r.get("opportunity_score")
        score_cell = (
            f'<td class="num" data-v="{esc(score)}">{esc(score)}<div class="bar"><span style="width:{min(max(score, 0), 100):.0f}%"></span></div></td>'
            if score is not None
            else '<td class="num muted" data-v="">—</td>'
        )
        dims = r.get("dimension_scores") or {}
        dim_text = ", ".join(f"{k.replace('_', ' ')} {v:g}" for k, v in dims.items())
        evidence = (
            f"<details><summary>Scores &amp; evidence</summary><p class=\"muted\">{esc(dim_text or 'No dimension scores')}</p><pre>{esc(r['review_evidence'])}</pre></details>"
            if r.get("review_evidence")
            else ""
        )
        if r.get("collected"):
            evidence += f'<p class="muted">Collected: {esc(summarize(r["collected"]))}</p>'
        niche_rows.append(
            f'<tr data-subject="{esc(r["subject"])}" data-format="{esc(r["format"])}" data-reviewed="{esc(r.get("dimensions_reviewed", 0))}">'
            f"<td>{esc(r['subject'])}</td><td>{esc(r['format'])}</td><td>{_status_badge(r)}{evidence}</td>{score_cell}"
            f"<td>{esc(r['advantage'])}</td><td>{esc(r['pilot'])}</td><td>{links}</td></tr>"
        )

    subject_options = "".join(f"<option>{esc(s)}</option>" for s in dict.fromkeys(r["subject"] for r in niches))
    format_options = "".join(f"<option>{esc(s)}</option>" for s in dict.fromkeys(r["format"] for r in niches))

    body = (
        f'<h1>Niche Lab</h1><p class="muted">Generated {esc(report.get("as_of"))}. Demand proxies are not YouTube demand; '
        "unknown is not zero. Scores are provisional, evidence-backed reviews, not predictions.</p>"
        f'<div class="cards">{cards}</div>'
        '<h2>Subject interest <span class="muted">(not a niche ranking)</span></h2>'
        '<p class="muted">Recent vs prior 28-day average daily Wikipedia views. Momentum is the change between them. HN counts are tech-biased.</p>'
        '<div class="table-wrap"><table data-sortable><thead><tr><th data-sort="text">Subject</th><th data-sort="num">Recent daily views</th>'
        '<th data-sort="num">Prior daily views</th><th data-sort="num">Momentum</th><th data-sort="num">Recent HN stories</th><th>Status</th></tr></thead>'
        f'<tbody>{"".join(subject_rows)}</tbody></table></div>'
        '<h2>Hypotheses</h2><div class="controls"><input id="q" type="search" placeholder="Search…" aria-label="Search hypotheses">'
        f'<select id="fsubject" aria-label="Subject"><option value="">All subjects</option>{subject_options}</select>'
        f'<select id="fformat" aria-label="Format"><option value="">All formats</option>{format_options}</select>'
        f'<label><input id="freviewed" type="checkbox"> Reviewed only</label><span class="muted">Showing <b id="shown">{len(niches)}</b></span></div>'
        '<div class="table-wrap"><table id="niches" data-sortable><thead><tr><th data-sort="text">Subject</th><th data-sort="text">Format</th>'
        '<th data-sort="text">Status</th><th data-sort="num">Score</th><th>Advantage</th><th>Pilot</th><th>Research</th></tr></thead>'
        f'<tbody>{"".join(niche_rows)}</tbody></table></div>'
        "<h2>Source coverage</h2><pre>"
        + esc(json.dumps({"coverage": report["coverage"], "errors": report.get("errors", {})}, indent=2))
        + "</pre>"
        f'<p class="muted">Score weights: {esc(", ".join(FIELDS))}. Review with <code>python -m niche_lab review</code> or fill review-template.csv by hand.</p>'
    )
    path.write_text(page("Niche Lab", body, SORT_FILTER_JS), encoding="utf-8")
